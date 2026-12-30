"""Optional real Linux frozen-binary/browser smoke with temporary legacy data.

Does not use real settings, migrate personal data or contact metadata services.
"""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import signal
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from linux_browser_smoke import Browser
from version import APP_NAME, APP_TAGLINE


async def close_browser(ws):
    import websockets
    try:
        async with websockets.connect(ws) as connection:
            await connection.send(json.dumps({'id':1,'method':'Browser.close','params':{}}))
    except Exception:
        # The process-group fallback below handles an already-closed browser.
        pass


async def render(ws, url, output):
    import websockets
    async with websockets.connect(ws,max_size=20*1024*1024) as connection:
        browser=Browser(connection)
        await browser.call('Page.enable')
        await browser.call('Emulation.setDeviceMetricsOverride',width=1440,height=1000,deviceScaleFactor=1,mobile=False)
        await browser.call('Network.enable')
        await browser.call('Network.setBlockedURLs',urls=['*github.com*','*steampowered.com*','*howlongtobeat.com*','*protondb.com*'])
        await browser.call('Page.navigate',url=url)
        await browser.wait('document.title === '+json.dumps(APP_NAME))
        await browser.wait('document.body.innerText.includes('+json.dumps(APP_TAGLINE)+')')
        await browser.wait("Boolean(document.querySelector('[data-testid=stTextInput]'))")
        if await browser.evaluate("Boolean(document.querySelector('[data-testid=stException]'))"):
            raise RuntimeError('Frozen application rendered an exception')
        await browser.screenshot(output/'frozen-onboarding.png')


def stop_process(process, process_group=False):
    if process is None:
        return
    if process_group:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    else:
        try:
            process.terminate()
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        if process_group:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            process.kill()
        process.wait(timeout=5)
    if process_group:
        # Chromium's main process can exit before its children. The profile is
        # disposable, so finish the whole group before deleting it.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--executable',required=True,type=Path)
    parser.add_argument('--browser',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    executable=args.executable.resolve()
    with tempfile.TemporaryDirectory(prefix='pecetracker-frozen-') as scratch:
        scratch=Path(scratch);data=scratch/'SteamLibraryTracker';data.mkdir()
        # Import only after path redirection; all mutations below are fixtures.
        import database
        with patch.object(database,'DATABASE_PATH',data/'library.db'),patch.object(database,'ensure_data_dir'):
            database.init_database()
            database.save_game_data(620,'Playing','legacy personal note fixture')
            database.save_hltb_metadata(620,'Portal 2','matched',hltb_id=42,match_confidence='manual')
        config=data/'config.json';config.write_text(json.dumps({'steam_id':'','steam_api_key':'','steam_profile':''}))
        lock=data/'instance.lock';lock.write_text('{"pid":0,"protocol":2}')
        inode=lock.stat().st_ino
        before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (data/'library.db',config)}
        # Streamlit calls xdg-open directly on Linux and ignores BROWSER.
        # Keep that automatic browser launch isolated from the real desktop,
        # and record the environment xdg-open receives: the frozen bundle
        # must not leak PyInstaller's bundled LD_LIBRARY_PATH into it.
        bin_dir=scratch/'bin';bin_dir.mkdir()
        xdg_env_path=scratch/'xdg-open-env.txt'
        xdg_open=bin_dir/'xdg-open'
        xdg_open.write_text('#!/bin/sh\nprintf \'LD_LIBRARY_PATH=%s\\n\' "${LD_LIBRARY_PATH-<unset>}" > "'+str(xdg_env_path)+'"\nprintf \'LD_LIBRARY_PATH_ORIG=%s\\n\' "${LD_LIBRARY_PATH_ORIG-<unset>}" >> "'+str(xdg_env_path)+'"\nexit 0\n')
        xdg_open.chmod(0o755)
        env=dict(os.environ,HOME=str(scratch),USERPROFILE=str(scratch),XDG_DATA_HOME=str(scratch),XDG_CONFIG_HOME=str(scratch),LOCALAPPDATA=str(scratch),PATH=str(bin_dir)+os.pathsep+os.environ.get('PATH',''),PYTHONDONTWRITEBYTECODE='1',BROWSER='/bin/true',HTTP_PROXY='http://127.0.0.1:9',HTTPS_PROXY='http://127.0.0.1:9',ALL_PROXY='http://127.0.0.1:9',NO_PROXY='127.0.0.1,localhost')
        # Deterministic pre-bundle state: the bootloader must add the
        # bundle path, and the launcher must strip it for xdg-open.
        env.pop('LD_LIBRARY_PATH',None);env.pop('LD_LIBRARY_PATH_ORIG',None)
        with (args.output/'frozen.log').open('w') as log,(args.output/'browser.log').open('w') as browser_log:
            app=subprocess.Popen([str(executable)],env=env,stdout=log,stderr=subprocess.STDOUT)
            browser=None
            try:
                state_path=data/'instance.json'
                for _ in range(150):
                    if app.poll() is not None:raise RuntimeError('Frozen process exited; see frozen.log')
                    if state_path.exists():
                        state=json.loads(state_path.read_text())
                        url=f"http://127.0.0.1:{state['port']}"
                        try:
                            with urlopen(url+'/_stcore/health',timeout=.5) as response:
                                if response.status==200:break
                        except OSError:pass
                    time.sleep(.1)
                else:raise RuntimeError('Frozen server did not become healthy')
                if state['pid']!=app.pid or state['protocol']!=2:raise RuntimeError('Unexpected ownership record')
                if lock.stat().st_ino!=inode:raise RuntimeError('Legacy lock inode was replaced')
                # The first launch's Streamlit browser open must reach the
                # fake xdg-open with no bundled LD_LIBRARY_PATH. The app
                # itself still runs with the bundled environment, so this
                # only passes when isolation happens at the launch boundary.
                for _ in range(100):
                    if xdg_env_path.exists():break
                    time.sleep(.1)
                else:raise RuntimeError('Streamlit did not invoke xdg-open')
                recorded=dict(line.split('=',1) for line in xdg_env_path.read_text().splitlines() if '=' in line)
                if recorded.get('LD_LIBRARY_PATH')!='<unset>' or recorded.get('LD_LIBRARY_PATH_ORIG')!='<unset>':raise RuntimeError(f'xdg-open received contaminated library path: {recorded}')
                # Same-version launch must reopen the verified owner, not start
                # another server or terminate the first one.
                second=subprocess.run([str(executable)],env=env,stdout=log,stderr=subprocess.STDOUT,timeout=20)
                if second.returncode or app.poll() is not None:raise RuntimeError('Second launch did not reopen the existing owner')
                if json.loads(state_path.read_text())['instance_token']!=state['instance_token']:raise RuntimeError('Second launch changed ownership')
                profile=scratch/'browser-profile'
                browser=subprocess.Popen([str(args.browser),'--disable-vivaldi','--headless=new','--disable-gpu','--no-first-run','--disable-background-networking','--disable-component-update','--disable-extensions','--disable-crash-reporter','--disable-breakpad','--no-default-browser-check','--remote-debugging-port=0','--user-data-dir='+str(profile),'about:blank'],env=env,stdout=browser_log,stderr=subprocess.STDOUT,start_new_session=True)
                active=profile/'DevToolsActivePort'
                for _ in range(100):
                    if browser.poll() is not None:raise RuntimeError('Browser exited; see browser.log')
                    if active.exists():break
                    time.sleep(.1)
                else:raise RuntimeError('Browser DevTools unavailable')
                port=active.read_text().splitlines()[0]
                with urlopen(f'http://127.0.0.1:{port}/json/list',timeout=2) as response:targets=json.load(response)
                with urlopen(f'http://127.0.0.1:{port}/json/version',timeout=2) as response:browser_ws=json.load(response)['webSocketDebuggerUrl']
                target=next(t for t in targets if t['type']=='page')
                try:
                    asyncio.run(render(target['webSocketDebuggerUrl'],url,args.output))
                finally:
                    asyncio.run(close_browser(browser_ws))
                    time.sleep(.5)
                after={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (data/'library.db',config)}
                if after!=before:raise RuntimeError('Onboarding changed existing SQLite/config fixture')
                with sqlite3.connect(data/'library.db') as connection:
                    if connection.execute('SELECT hltb_id,match_confidence FROM hltb_metadata WHERE appid=620').fetchone()!=(42,'manual'):raise RuntimeError('Manual HLTB fixture changed')
                if (scratch/'Pecetracker').exists():raise RuntimeError('A second data directory was created')
                print('Frozen Linux smoke passed: Pecetracker title/tagline, legacy data unchanged, manual ID, native lock, second launch and xdg-open library-path isolation',flush=True)
            finally:
                stop_process(browser,process_group=True)
                stop_process(app)


if __name__=='__main__':
    main()
