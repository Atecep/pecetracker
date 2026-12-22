from version import REVIEW_SCORE_LABEL
import altair as alt
from html import escape as html_escape
import math
import pandas as pd
import streamlit as st

from database import (
    get_all_game_metadata,
    get_all_hltb_metadata,
    get_app_state,
    get_metadata_unavailable_appids,
    set_app_state,
)
from metadata_background import request_metadata_recheck
from constants import (
    GAMES_PER_ROW,
    PAGE_SIZE,
    STATUSES,
    STATUS_BACKLOG,
    STATUS_COLORS,
    STATUS_FINISHED,
    STATUS_PLAYING,
    STATUS_UNPLAYED,
    format_status,
)
from ui.common import (
    get_cover_fallback,
    get_game_image,
    open_game_dialog,
    save_gallery_status,
    shorten_game_title,
)
from ui.smart_pick_dialog import show_smart_pick


def _selected_statuses_from_chart_state(chart_state):
    """Extract selected statuses from an Altair/Streamlit event."""

    if not chart_state:
        return []

    try:
        selection = chart_state["selection"]
    except (KeyError, TypeError):
        try:
            selection = chart_state.selection
        except AttributeError:
            return []

    try:
        selected_points = selection[
            "library_status_selection"
        ]
    except (KeyError, TypeError):
        try:
            selected_points = (
                selection.library_status_selection
            )
        except AttributeError:
            return []

    selected_statuses = []

    for point in selected_points or []:

        if isinstance(point, dict):
            status = point.get("Filter")
        else:
            try:
                status = point["Filter"]
            except (KeyError, TypeError):
                status = None

        if (
            status in STATUSES
            and status not in selected_statuses
        ):
            selected_statuses.append(status)

    return selected_statuses

def _refresh_library_status_chart():
    """Force the chart to reflect the current status filter."""
    st.session_state.library_status_chart_version += 1


def _toggle_status_filter(status):
    """Badge-pill click: toggle one status filter and resync the chart."""
    current = list(
        st.session_state.get(
            "status_filters",
            []
        )
    )
    if status in current:
        current.remove(
            status
        )
    else:
        current.append(
            status
        )
    st.session_state.status_filters = current
    st.session_state.library_status_chart_version += 1


def _guard_order_selection():
    """Segmented control allows deselect; keep the last chosen order."""
    value = st.session_state.get(
        "library_order"
    )
    if value is None:
        value = st.session_state.get(
            "library_order_last_good",
            "Descending",
        )
    st.session_state.library_order_last_good = value
    st.session_state.library_order = value


def _guard_view_mode():
    """Segmented control allows deselect; keep the last chosen view.

    The choice is persisted in app_state so the gallery reopens
    in the same view on future sessions.
    """
    value = st.session_state.get(
        "library_view_mode"
    )
    if value is None:
        value = st.session_state.get(
            "library_view_mode_last_good",
            "Grid",
        )
    st.session_state.library_view_mode_last_good = value
    st.session_state.library_view_mode = value
    try:
        set_app_state(
            "library_view_mode",
            value
        )
    except Exception:
        # A UI preference must never crash the gallery.
        pass


def _quick_status_selectbox(game):
    """Compact status selector shared by grid cards and list rows."""

    appid = int(game["AppID"])

    current_status = game["Status"]

    if current_status in STATUSES:
        current_index = STATUSES.index(
            current_status
        )
    else:
        current_index = 0

    status_key = (
        f"gallery_status_{appid}_{current_index}"
    )

    st.selectbox(
        "Status",
        STATUSES,
        index=current_index,
        format_func=format_status,
        key=status_key,
        label_visibility="collapsed",
        on_change=save_gallery_status,
        args=(
            appid,
            status_key
        )
    )


_LIST_CHIP_STYLE = (
    "background: rgba(255, 255, 255, 0.055);"
    "border-radius: 6px;"
    "padding: 1px 8px;"
    "color: #8fa3b8;"
    "font-size: 0.75rem;"
    "white-space: nowrap;"
)


def _list_chip_cell(*chip_texts):
    """Render chips inside one right-aligned, fixed-width cell.

    Each cell (review, HLTB lengths) has a fixed-width column, so
    cells of the same kind share their right edge across rows no
    matter how long the text is. Chips passed together sit side by
    side inside the same cell.
    """

    chips = [text for text in chip_texts if text]

    if not chips:
        return

    spans = "".join(
        f'<span style="{_LIST_CHIP_STYLE}">'
        f'{chip}'
        f'</span>'
        for chip in chips
    )

    st.markdown(
        '<div style="display: flex;'
        ' gap: 6px; align-items: center;'
        ' justify-content: flex-end;">'
        + spans
        + '</div>',
        unsafe_allow_html=True
    )


def _rgba(hex_color, alpha):
    red, green, blue = (
        int(hex_color[index:index + 2], 16)
        for index in (1, 3, 5)
    )
    return f"rgba({red}, {green}, {blue}, {alpha})"


def _status_pill_css(status_data, selected_statuses):
    """Style each filter pill as a status-colored badge button."""
    rules = []

    for index, item in enumerate(status_data):
        color = STATUS_COLORS[item["Filter"]]
        active = item["Filter"] in selected_statuses

        if active:
            background = color
            text = "#0a141f"
            border = color
        else:
            background = _rgba(color, 0.10)
            text = color
            border = _rgba(color, 0.40)

        rules.append(
            f"""
            .st-key-status_pill_{index} button {{
                background: {background} !important;
                border: 1px solid {border} !important;
                border-radius: 999px !important;
                padding: 0.18rem 0.75rem !important;
                min-height: 0 !important;
                font-size: 0.82rem !important;
                font-weight: 600 !important;
            }}

            .st-key-status_pill_{index} button,
            .st-key-status_pill_{index} button * {{
                color: {text} !important;
            }}

            .st-key-status_pill_{index} button:hover {{
                filter: brightness(1.15);
            }}
            """
        )

    return "<style>" + "".join(rules) + "</style>"


def _set_metadata_only_view(enabled):
    """Toggle the technical Steam-metadata-only library view."""
    st.session_state.library_metadata_only = bool(enabled)

    if enabled:
        st.session_state.library_hltb_metadata_only = False

    st.session_state.gallery_page = 1
    st.session_state.library_scroll_to_top = True


def _set_hltb_metadata_only_view(enabled):
    """Toggle the technical HLTB-metadata-only library view."""
    st.session_state.library_hltb_metadata_only = bool(enabled)

    if enabled:
        st.session_state.library_metadata_only = False

    st.session_state.gallery_page = 1
    st.session_state.library_scroll_to_top = True


def _render_metadata_view_controls(
    position,
    total_results,
    library_df,
    metadata_unavailable_appids,
):
    """Render controls for the metadata-only library view."""

    # Keep the top navigation deliberately minimal.
    if position == "top":
        st.button(
            "Show all games",
            type="tertiary",
            key="show_all_games_top",
            on_click=_set_metadata_only_view,
            args=(False,),
        )
        return

    # Keep the bottom metadata controls simple and left-aligned.
    # This avoids wide-page column layouts pushing actions toward the centre.
    st.caption(
        f"Showing {total_results} games without metadata"
    )

    if st.button(
        "Check for metadata updates",
        type="tertiary",
        key=f"recheck_metadata_{position}",
    ):
        queued = request_metadata_recheck(
            library_df.to_dict("records"),
            metadata_unavailable_appids,
        )

        if queued > 0:
            st.toast(
                f"Checking metadata for {queued} game"
                + ("s" if queued != 1 else "")
                + "."
            )
        else:
            st.toast(
                "Metadata recheck is already queued."
            )

    st.button(
        "Show all games",
        type="tertiary",
        key=f"show_all_games_{position}",
        on_click=_set_metadata_only_view,
        args=(False,),
    )


def _render_hltb_metadata_view_controls(
    position,
    total_results,
):
    """Render controls for the HLTB-metadata-only library view."""

    if position == "top":
        st.button(
            "Show all games",
            type="tertiary",
            key="show_all_games_hltb_top",
            on_click=_set_hltb_metadata_only_view,
            args=(False,),
        )
        return

    st.caption(
        f"Showing {total_results} games without HLTB metadata"
    )

    st.button(
        "Show all games",
        type="tertiary",
        key=f"show_all_games_hltb_{position}",
        on_click=_set_hltb_metadata_only_view,
        args=(False,),
    )


def _render_gallery_pagination(
    total_results,
    current_page,
    total_pages,
    position,
    metadata_only=False,
    hltb_metadata_only=False,
    library_df=None,
    metadata_unavailable_appids=None,
):
    """Render compact pagination controls at the top or bottom."""

    results_col, prev_col, page_col, next_col = st.columns(
        [7.2, 0.55, 0.75, 0.55],
        vertical_alignment="top",
        gap="small"
    )

    with results_col:
        if metadata_only:
            _render_metadata_view_controls(
                position=position,
                total_results=total_results,
                library_df=library_df,
                metadata_unavailable_appids=metadata_unavailable_appids,
            )
        elif hltb_metadata_only:
            _render_hltb_metadata_view_controls(
                position=position,
                total_results=total_results,
            )
        else:
            st.markdown(
                f"**{total_results} games found**"
            )

    with prev_col:
        if st.button(
            "←",
            width="stretch",
            disabled=current_page <= 1,
            key=f"gallery_previous_page_{position}"
        ):
            st.session_state.gallery_page -= 1
            st.session_state.library_scroll_to_top = True
            st.rerun()

    with page_col:
        st.markdown(
            f"<div style='text-align:center; font-weight:600;'>"
            f"{current_page} / {total_pages}"
            f"</div>",
            unsafe_allow_html=True
        )

    with next_col:
        if st.button(
            "→",
            width="stretch",
            disabled=current_page >= total_pages,
            key=f"gallery_next_page_{position}"
        ):
            st.session_state.gallery_page += 1
            st.session_state.library_scroll_to_top = True
            st.rerun()


def render_library_overview(
    total_games,
    playing_games,
    backlog_games,
    unplayed_games,
    finished_games
):
    """Display and control the filter through the segmented bar."""

    status_data = [
        {
            "Status": "Playing",
            "Filter": STATUS_PLAYING,
            "Games": playing_games,
        },
        {
            "Status": "Backlog",
            "Filter": STATUS_BACKLOG,
            "Games": backlog_games,
        },
        {
            "Status": "Never played",
            "Filter": STATUS_UNPLAYED,
            "Games": unplayed_games,
        },
        {
            "Status": "Finished",
            "Filter": STATUS_FINISHED,
            "Games": finished_games,
        },
    ]

    for item in status_data:
        item["Percentage"] = (
            item["Games"] / total_games * 100
            if total_games > 0
            else 0
        )
        item["Group"] = "Library"

    selected_statuses = list(
        st.session_state.get(
            "status_filters",
            []
        )
    )

    # The Altair selection is used only to detect the clicked segment.
    # The actual filter state lives in st.session_state["status_filters"].
    #
    # This avoids a Streamlit/Altair issue when only one status is selected:
    # the chart selection may look active while the widget's internal
    # selection remains empty, so clicking the only segment to deselect it
    # may not trigger a change.
    if "library_status_chart_version" not in st.session_state:
        st.session_state.library_status_chart_version = 0

    chart_version = st.session_state.library_status_chart_version

    chart_key = (
        "library_status_chart_"
        + str(chart_version)
    )

    status_selection = alt.selection_point(
        name="library_status_selection",
        fields=["Filter"],
        toggle=False,
        clear=False
    )

    for item in status_data:
        item["Selected"] = (
            not selected_statuses
            or item["Filter"] in selected_statuses
        )

    chart_data = pd.DataFrame(status_data)

    header_col, stats_col, spacer_col = st.columns(
        [2.5, 5.0, 2.5],
        vertical_alignment="center",
        gap="small",
    )

    with header_col:
        st.markdown(
            f"**🎮 {total_games} games in your library**"
        )

    with stats_col:
        st.markdown(
            _status_pill_css(
                status_data,
                selected_statuses
            ),
            unsafe_allow_html=True,
        )
        with st.container(
            horizontal=True,
            gap="small",
            horizontal_alignment="center",
            vertical_alignment="center",
        ):
            for index, item in enumerate(status_data):
                st.button(
                    f"{item['Status']} · {item['Games']}",
                    key=f"status_pill_{index}",
                    width="content",
                    help=(
                        f"{item['Percentage']:.1f}% of your library"
                    ),
                    on_click=_toggle_status_filter,
                    args=(item["Filter"],),
                )

    chart = (
        alt.Chart(chart_data)
        .mark_bar(
            cornerRadius=5
        )
        .encode(
            x=alt.X(
                "Games:Q",
                stack="zero",
                axis=None,
                title=None,
                scale=alt.Scale(
                    domain=[0, total_games],
                    nice=False
                )
            ),
            y=alt.Y(
                "Group:N",
                axis=None,
                title=None
            ),
            color=alt.Color(
                "Status:N",
                scale=alt.Scale(
                    domain=[
                        "Playing",
                        "Backlog",
                        "Never played",
                        "Finished",
                    ],
                    range=[
                        STATUS_COLORS[STATUS_PLAYING],
                        STATUS_COLORS[STATUS_BACKLOG],
                        STATUS_COLORS[STATUS_UNPLAYED],
                        STATUS_COLORS[STATUS_FINISHED],
                    ]
                ),
                legend=None
            ),
            opacity=alt.condition(
                "datum.Selected",
                alt.value(1.0),
                alt.value(0.28)
            ),
            tooltip=[
                alt.Tooltip(
                    "Status:N",
                    title="Status"
                ),
                alt.Tooltip(
                    "Games:Q",
                    title="Games",
                    format=",.0f"
                ),
                alt.Tooltip(
                    "Percentage:Q",
                    title="Percentage",
                    format=".1f"
                ),
            ]
        )
        .add_params(
            status_selection
        )
        .properties(
            height=38
        )
    )

    def sync_status_filter_from_chart():
        chart_state = st.session_state.get(
            chart_key
        )

        clicked_statuses = (
            _selected_statuses_from_chart_state(
                chart_state
            )
        )

        if not clicked_statuses:
            return

        clicked_status = clicked_statuses[-1]

        current_statuses = list(
            st.session_state.get(
                "status_filters",
                []
            )
        )

        if clicked_status in current_statuses:
            current_statuses.remove(
                clicked_status
            )
        else:
            current_statuses.append(
                clicked_status
            )

        st.session_state.status_filters = (
            current_statuses
        )

        # New chart instance: the internal selection resets to empty.
        # This makes each click behave like a true toggle.
        st.session_state.library_status_chart_version += 1

    st.altair_chart(
        chart,
        width="stretch",
        key=chart_key,
        on_select=sync_status_filter_from_chart,
        selection_mode="library_status_selection"
    )


def render_library(df):
    metadata_view_param = st.query_params.get("metadata_view")

    if metadata_view_param == "steam":
        st.session_state.library_metadata_only = True
        st.session_state.library_hltb_metadata_only = False
        st.session_state.gallery_page = 1
        st.session_state.library_scroll_to_top = True
        del st.query_params["metadata_view"]
        st.rerun()

    if metadata_view_param == "hltb":
        st.session_state.library_metadata_only = False
        st.session_state.library_hltb_metadata_only = True
        st.session_state.gallery_page = 1
        st.session_state.library_scroll_to_top = True
        del st.query_params["metadata_view"]
        st.rerun()

    # Stable anchor used when switching between the normal library and the
    # metadata-unavailable view. It lives in the parent Streamlit document,
    # so the tiny component below can reliably scroll to it after a rerun.
    st.markdown(
        "<div id='library-top-anchor' style='height:0; margin:0; padding:0;'></div>",
        unsafe_allow_html=True
    )

    if st.session_state.pop("library_scroll_to_top", False):
        # st.iframe accepts trusted raw HTML and allows JavaScript to access
        # the same-origin Streamlit parent document. This replaces the
        # deprecated st.components.v1.html helper.
        st.iframe(
            """
            <script>
            const parentDocument = window.parent.document;

            const scrollToLibraryTop = () => {
                const anchor = parentDocument.getElementById('library-top-anchor');

                if (anchor) {
                    anchor.scrollIntoView({
                        behavior: 'smooth',
                        block: 'start'
                    });
                    return true;
                }

                return false;
            };

            if (!scrollToLibraryTop()) {
                setTimeout(scrollToLibraryTop, 80);
                setTimeout(scrollToLibraryTop, 220);
            }
            </script>
            """,
            height=1
        )

    total_games = len(df)

    status_counts = df["Status"].value_counts()

    finished_games = int(
        status_counts.get(
            STATUS_FINISHED,
            0
        )
    )

    playing_games = int(
        status_counts.get(
            STATUS_PLAYING,
            0
        )
    )

    backlog_games = int(
        status_counts.get(
            STATUS_BACKLOG,
            0
        )
    )

    unplayed_games = int(
        status_counts.get(
            STATUS_UNPLAYED,
            0
        )
    )

    # =====================================================
    # LIBRARY OVERVIEW
    # =====================================================

    render_library_overview(
        total_games=total_games,
        playing_games=playing_games,
        backlog_games=backlog_games,
        unplayed_games=unplayed_games,
        finished_games=finished_games
    )

    if st.session_state.pop(
        "open_smart_pick_dialog",
        False
    ):
        show_smart_pick(df)

    # =====================================================
    # LIBRARY TOOLBAR
    # =====================================================

    metadata_unavailable_appids = set(
        get_metadata_unavailable_appids()
    )

    metadata_unavailable_count = int(
        df["AppID"].isin(
            metadata_unavailable_appids
        ).sum()
    )

    if "library_metadata_only" not in st.session_state:
        st.session_state.library_metadata_only = False

    if (
        st.session_state.library_metadata_only
        and metadata_unavailable_count == 0
    ):
        st.session_state.library_metadata_only = False

    metadata_only = bool(
        st.session_state.library_metadata_only
    )

    hltb_metadata = get_all_hltb_metadata()
    hltb_matched_appids = {
        int(appid)
        for appid, metadata in hltb_metadata.items()
        if metadata.get("state") == "matched"
    }

    hltb_metadata_unavailable_appids = {
        int(appid)
        for appid in df["AppID"].tolist()
        if int(appid) not in hltb_matched_appids
    }

    hltb_metadata_unavailable_count = int(
        df["AppID"].isin(
            hltb_metadata_unavailable_appids
        ).sum()
    )

    if "library_hltb_metadata_only" not in st.session_state:
        st.session_state.library_hltb_metadata_only = False

    if (
        st.session_state.library_hltb_metadata_only
        and hltb_metadata_unavailable_count == 0
    ):
        st.session_state.library_hltb_metadata_only = False

    hltb_metadata_only = bool(
        st.session_state.library_hltb_metadata_only
    )

    (
        search_col,
        status_col,
        sort_col,
        order_col,
        view_col,
        pager_col,
    ) = st.columns(
        [1.9, 1.35, 1.2, 1.25, 0.8, 1.75]
    )

    # -----------------------------------------------------
    # Search
    # -----------------------------------------------------

    with search_col:

        search_term = st.text_input(
            "🔎 Search",
            placeholder=(
                "e.g. Borderlands, Resident Evil, Mass Effect..."
            ),
            label_visibility="collapsed",
            help="Search the library by game name",
            key="library_search"
        )

    # -----------------------------------------------------
    # Status
    # -----------------------------------------------------

    with status_col:

        status_filters = st.multiselect(
            "Status",
            STATUSES,
            format_func=format_status,
            key="status_filters",
            placeholder="All statuses",
            label_visibility="collapsed",
            help="Filter the gallery by status",
            on_change=_refresh_library_status_chart
        )

    # -----------------------------------------------------
    # Contextual default sorting
    # -----------------------------------------------------

    status_signature = tuple(status_filters)
    previous_status_signature = st.session_state.get(
        "library_sort_status_signature"
    )

    only_never_played = (
        len(status_filters) == 1
        and status_filters[0] == STATUS_UNPLAYED
    )

    previously_only_never_played = (
        previous_status_signature == (STATUS_UNPLAYED,)
    )

    if previous_status_signature != status_signature:
        if only_never_played:
            # Entering the Never played-only view gets a useful alphabetical
            # default. The user can still change it afterwards.
            st.session_state.library_sort_v2 = "Name"
            st.session_state.library_order = "Ascending"
            st.session_state.library_never_played_auto_sort = True

        elif (
            previously_only_never_played
            and st.session_state.get(
                "library_never_played_auto_sort",
                False,
            )
        ):
            # Restore the normal library default only if the user did not
            # override the automatic Never played ordering.
            st.session_state.library_sort_v2 = "Hours Played"
            st.session_state.library_order = "Descending"
            st.session_state.library_never_played_auto_sort = False

        st.session_state.library_sort_status_signature = status_signature

    # -----------------------------------------------------
    # Sort by
    # -----------------------------------------------------

    with sort_col:

        sort_options = [
            "Name",
            "Hours Played",
            "HLTB Main Story",
            "HLTB Main + Extras",
            "HLTB Completionist",
            REVIEW_SCORE_LABEL,
        ]

        # Retain an existing browser session across the visible label change.
        if st.session_state.get("library_sort_v2") == "SLT Review Score":
            st.session_state.library_sort_v2 = REVIEW_SCORE_LABEL

        if "library_sort_v2" not in st.session_state:
            st.session_state.library_sort_v2 = "Hours Played"

        sort_by = st.selectbox(
            "Sort by",
            sort_options,
            format_func=lambda value: f"Sort · {value}",
            label_visibility="collapsed",
            help="Sort the gallery by",
            key="library_sort_v2"
        )

    # -----------------------------------------------------
    # Order
    # -----------------------------------------------------

    with order_col:

        order = st.segmented_control(
            "Order",
            [
                "Descending",
                "Ascending",
            ],
            label_visibility="collapsed",
            help="Sort direction",
            on_change=_guard_order_selection,
            key="library_order"
        )

    # -----------------------------------------------------
    # View mode
    # -----------------------------------------------------

    with view_col:

        if (
            "library_view_mode"
            not in st.session_state
        ):
            try:
                stored_view_mode = get_app_state(
                    "library_view_mode",
                    "Grid",
                )
            except Exception:
                stored_view_mode = "Grid"

            st.session_state.library_view_mode = (
                "List"
                if stored_view_mode == "List"
                else "Grid"
            )

        view_mode = st.segmented_control(
            "View",
            ["Grid", "List"],
            label_visibility="collapsed",
            help="Gallery view: grid or list",
            on_change=_guard_view_mode,
            key="library_view_mode"
        ) or "Grid"

    # If the user changes away from the automatic Never played default,
    # do not overwrite that choice when leaving the view.
    if only_never_played and (
        sort_by != "Name"
        or order != "Ascending"
    ):
        st.session_state.library_never_played_auto_sort = False

    # =====================================================
    # SEARCH + FILTERS
    # =====================================================

    filtered_df = df.copy()

    # -----------------------------------------------------
    # Search
    # -----------------------------------------------------

    if search_term:

        filtered_df = filtered_df[
            filtered_df["Game"]
            .str.contains(
                search_term,
                case=False,
                na=False,
                regex=False,
            )
        ]

    # -----------------------------------------------------
    # Status
    # -----------------------------------------------------

    if status_filters:

        filtered_df = filtered_df[
            filtered_df["Status"].isin(
                status_filters
            )
        ]

    # -----------------------------------------------------
    # Metadata unavailable
    # -----------------------------------------------------

    if metadata_only:
        filtered_df = filtered_df[
            filtered_df["AppID"].isin(
                metadata_unavailable_appids
            )
        ]

    if hltb_metadata_only:
        filtered_df = filtered_df[
            filtered_df["AppID"].isin(
                hltb_metadata_unavailable_appids
            )
        ]

    # =====================================================
    # SORTING
    # =====================================================

    ascending = (
        order == "Ascending"
    )

    # -----------------------------------------------------
    # Hours played
    # -----------------------------------------------------

    if sort_by == "Hours Played":

        # Finished games always stay at the end
        filtered_df["Finished_sort"] = (
            filtered_df["Status"]
            == STATUS_FINISHED
        )

        filtered_df = (
            filtered_df
            .sort_values(
                by=[
                    "Finished_sort",
                    "Hours"
                ],
                ascending=[
                    True,
                    ascending
                ]
            )
            .drop(
                columns=["Finished_sort"]
            )
        )

    # -----------------------------------------------------
    # HowLongToBeat duration
    # -----------------------------------------------------

    elif sort_by in {
        "HLTB Main Story",
        "HLTB Main + Extras",
        "HLTB Completionist",
    }:
        duration_fallbacks = {
            "HLTB Main Story": (
                "main_story",
                "main_extra",
                "completionist",
            ),
            "HLTB Main + Extras": (
                "main_extra",
                "completionist",
                "main_story",
            ),
            "HLTB Completionist": (
                "completionist",
                "main_extra",
                "main_story",
            ),
        }[sort_by]

        # HLTB sorting only reads the local SQLite cache. It never triggers
        # requests to HowLongToBeat. If the selected duration is unavailable,
        # use the closest available HLTB duration as a sorting fallback. The
        # modal still shows only the real values returned by HLTB.
        hltb_metadata = get_all_hltb_metadata()

        duration_by_appid = {}
        for appid, metadata in hltb_metadata.items():
            if metadata.get("state") != "matched":
                continue

            for field in duration_fallbacks:
                value = metadata.get(field)
                if value is not None:
                    duration_by_appid[appid] = value
                    break

        filtered_df["_HLTB_duration"] = pd.to_numeric(
            filtered_df["AppID"].map(duration_by_appid),
            errors="coerce",
        )
        filtered_df["_HLTB_missing"] = (
            filtered_df["_HLTB_duration"].isna()
        )
        filtered_df["_Game_sort"] = (
            filtered_df["Game"].str.lower()
        )

        filtered_df = (
            filtered_df
            .sort_values(
                by=[
                    "_HLTB_missing",
                    "_HLTB_duration",
                    "_Game_sort",
                ],
                ascending=[
                    True,
                    ascending,
                    True,
                ],
                na_position="last",
            )
            .drop(
                columns=[
                    "_HLTB_duration",
                    "_HLTB_missing",
                    "_Game_sort",
                ]
            )
        )

    # -----------------------------------------------------
    # Name
    # -----------------------------------------------------

    elif sort_by == "Name":

        filtered_df = (
            filtered_df
            .sort_values(
                by="Game",
                ascending=ascending,
                key=lambda column:
                    column.str.lower()
            )
        )

    # -----------------------------------------------------
    # Pecetracker Review Score
    # -----------------------------------------------------

    elif sort_by == REVIEW_SCORE_LABEL:
        # Reviews already live in the local SQLite metadata cache. Reading
        # them here never triggers a Steam request. Ranking uses the lower
        # bound of a 95% Wilson score interval so that tiny samples do not
        # outrank very highly rated games with substantial review counts.
        metadata_by_appid = get_all_game_metadata()

        positive_percentage = {
            appid: metadata.get("positive_percentage")
            for appid, metadata in metadata_by_appid.items()
        }

        total_reviews = {
            appid: metadata.get("total_reviews")
            for appid, metadata in metadata_by_appid.items()
        }

        filtered_df["_Review_percentage"] = (
            pd.to_numeric(
                filtered_df["AppID"].map(positive_percentage),
                errors="coerce",
            )
        )
        filtered_df["_Total_reviews"] = (
            pd.to_numeric(
                filtered_df["AppID"].map(total_reviews),
                errors="coerce",
            )
        )

        def _wilson_lower_bound(row):
            percentage = row["_Review_percentage"]
            total = row["_Total_reviews"]

            if pd.isna(percentage) or pd.isna(total) or total <= 0:
                return float("nan")

            p_hat = max(0.0, min(1.0, float(percentage) / 100.0))
            n = float(total)
            z = 1.96  # 95% confidence interval
            z_squared = z * z

            numerator = (
                p_hat
                + z_squared / (2.0 * n)
                - z
                * math.sqrt(
                    (p_hat * (1.0 - p_hat) / n)
                    + z_squared / (4.0 * n * n)
                )
            )
            denominator = 1.0 + z_squared / n
            return numerator / denominator

        filtered_df["_Wilson_score"] = filtered_df.apply(
            _wilson_lower_bound,
            axis=1,
        )
        filtered_df["_Reviews_missing"] = (
            filtered_df["_Wilson_score"].isna()
        )
        filtered_df["_Game_sort"] = (
            filtered_df["Game"].str.lower()
        )

        filtered_df = (
            filtered_df
            .sort_values(
                by=[
                    "_Reviews_missing",
                    "_Wilson_score",
                    "_Total_reviews",
                    "_Game_sort",
                ],
                ascending=[
                    True,
                    ascending,
                    False,
                    True,
                ],
                na_position="last",
            )
            .drop(
                columns=[
                    "_Review_percentage",
                    "_Total_reviews",
                    "_Wilson_score",
                    "_Reviews_missing",
                    "_Game_sort",
                ]
            )
        )

    # =====================================================
    # GALLERY
    # =====================================================

    # -------------------------------------------------
    # Pagination
    # -------------------------------------------------

    # If search/filter/sorting changes:
    # return to page 1
    filter_signature = (
        search_term,
        tuple(status_filters),
        metadata_only,
        hltb_metadata_only,
        sort_by,
        order
    )

    previous_filter_signature = (
        st.session_state.get(
            "gallery_filter_signature"
        )
    )

    if previous_filter_signature is None:

        st.session_state[
            "gallery_filter_signature"
        ] = filter_signature

    elif previous_filter_signature != filter_signature:

        st.session_state.gallery_page = 1

        st.session_state[
            "gallery_filter_signature"
        ] = filter_signature

    total_results = len(
        filtered_df
    )

    if total_results == 0:

        if metadata_only:
            _render_metadata_view_controls(
                position="empty",
                total_results=0,
                library_df=df,
                metadata_unavailable_appids=metadata_unavailable_appids,
            )

            st.info(
                "🎮 No games without Steam metadata match the current filters."
            )

        elif hltb_metadata_only:
            _render_hltb_metadata_view_controls(
                position="empty",
                total_results=0,
            )

            st.info(
                "🎮 No games without HLTB metadata match the current filters."
            )

        else:
            st.markdown(
                "**0 games found**"
            )

            if search_term and status_filters:
                st.info(
                    "🔎 No games match your search and the selected "
                    "statuses. Try changing the filters."
                )

            elif search_term:
                st.info(
                    "🔎 No games match your search. "
                    "Try another name."
                )

            elif status_filters:
                st.info(
                    "🎮 There are no games with the selected statuses."
                )

            else:
                st.info(
                    "🎮 There are no games to show."
                )

        st.stop()

    total_pages = max(
        1,
        (
            total_results
            + PAGE_SIZE
            - 1
        ) // PAGE_SIZE
    )

    if (
        st.session_state.gallery_page
        > total_pages
    ):
        st.session_state.gallery_page = (
            total_pages
        )

    current_page = (
        st.session_state.gallery_page
    )

    # -------------------------------------------------
    # Results + compact navigation (top)
    #
    # In the normal view the pager lives inside the
    # toolbar row (pager_col, filled here because the
    # page numbers are only known now). The dedicated
    # top row remains for the metadata views, which
    # carry their own controls in that slot.
    # -------------------------------------------------

    if metadata_only or hltb_metadata_only:

        _render_gallery_pagination(
            total_results=total_results,
            current_page=current_page,
            total_pages=total_pages,
            position="top",
            metadata_only=metadata_only,
            hltb_metadata_only=hltb_metadata_only,
            library_df=df,
            metadata_unavailable_appids=metadata_unavailable_appids,
        )

    else:

        with pager_col:

            with st.container(
                horizontal=True,
                gap="small",
                horizontal_alignment="right",
                vertical_alignment="center",
            ):

                st.markdown(
                    f'<span style="color: #8fa3b8;'
                    f'font-size: 0.85rem;'
                    f'white-space: nowrap;">'
                    f'{total_results} games found</span>',
                    unsafe_allow_html=True
                )

                if st.button(
                    "←",
                    disabled=current_page <= 1,
                    key="toolbar_previous_page"
                ):
                    st.session_state.gallery_page -= 1
                    st.session_state.library_scroll_to_top = True
                    st.rerun()

                st.markdown(
                    f"**{current_page} / {total_pages}**"
                )

                if st.button(
                    "→",
                    disabled=current_page >= total_pages,
                    key="toolbar_next_page"
                ):
                    st.session_state.gallery_page += 1
                    st.session_state.library_scroll_to_top = True
                    st.rerun()

    # -------------------------------------------------
    # Games on this page
    # -------------------------------------------------

    start_index = (
        current_page - 1
    ) * PAGE_SIZE

    end_index = (
        start_index
        + PAGE_SIZE
    )

    gallery_df = filtered_df.iloc[
        start_index:end_index
    ]

    # -------------------------------------------------
    # List-view data chips (reviews + HLTB)
    # -------------------------------------------------

    list_chips_by_appid = {}

    if view_mode == "List":

        # Read-only SQLite lookups, same caches the sort
        # options use. They never trigger network requests.
        metadata_by_appid = get_all_game_metadata()
        hltb_by_appid = get_all_hltb_metadata()

        for appid in gallery_df["AppID"]:

            appid = int(appid)

            metadata = metadata_by_appid.get(appid)
            hltb = hltb_by_appid.get(appid)

            positive = (
                metadata.get("positive_percentage")
                if metadata
                else None
            )
            total = (
                metadata.get("total_reviews")
                if metadata
                else None
            )

            review_chip = None

            if (
                positive is not None
                and total is not None
                and total > 0
            ):
                review_chip = f"\U0001F44D {positive:.1f}%"

            story_chip = None
            extras_chip = None

            if (
                hltb is not None
                and hltb.get("state") == "matched"
            ):
                if hltb.get("main_story") is not None:
                    story_chip = (
                        f"HLTB Story "
                        f"{hltb['main_story']:.1f} h"
                    )
                if hltb.get("main_extra") is not None:
                    extras_chip = (
                        f"Main + Extras "
                        f"{hltb['main_extra']:.1f} h"
                    )

            genres = (
                metadata.get("genres")
                if metadata
                else None
            ) or []

            list_chips_by_appid[appid] = (
                review_chip,
                story_chip,
                extras_chip,
                " · ".join(genres),
            )

    # -------------------------------------------------
    # Smooth clickable covers
    # -------------------------------------------------

    game_button_css = []

    for _, css_game in gallery_df.iterrows():

        css_appid = int(
            css_game["AppID"]
        )

        css_image_url = get_game_image(
            css_appid
        )

        cover_fallback_url = get_cover_fallback(
            css_appid,
            css_game["Game"]
        )

        if view_mode == "List":

            game_button_css.append(
                f"""
                .st-key-list_cover_{css_appid} button {{
                    width: 100% !important;
                    min-height: 0 !important;
                    height: auto !important;
                    aspect-ratio: 460 / 215 !important;
                    padding: 0 !important;
                    border: 0 !important;
                    border-radius: 6px !important;
                    background-image: url("{css_image_url}"), url("{cover_fallback_url}") !important;
                    background-size: cover, cover !important;
                    background-position: center, center !important;
                    background-repeat: no-repeat !important;
                    color: transparent !important;
                    font-size: 0 !important;
                    box-shadow: none !important;
                    overflow: hidden !important;
                }}

                .st-key-list_cover_{css_appid} button p {{
                    font-size: 0 !important;
                    color: transparent !important;
                }}

                .st-key-list_cover_{css_appid} button:hover {{
                    filter: brightness(1.12);
                }}
                """
            )

            continue

        status_color = STATUS_COLORS.get(css_game["Status"])

        hours_value = float(css_game["Hours"])
        hours_pill_css = ""
        if hours_value > 0:
            hours_pill_css = f"""
            .st-key-open_game_{css_appid} button::before {{
                content: "{hours_value:.1f} h";
                position: absolute;
                bottom: 8px;
                left: 8px;
                padding: 1px 7px;
                border-radius: 999px;
                background: rgba(0, 0, 0, 0.66);
                color: #ffffff;
                font-size: 0.68rem;
                font-weight: 600;
                line-height: 1.4;
                pointer-events: none;
            }}
            """

        status_dot_css = ""
        if status_color:
            status_dot_css = f"""
            .st-key-open_game_{css_appid} button::after {{
                content: "";
                position: absolute;
                top: 8px;
                left: 8px;
                width: 10px;
                height: 10px;
                border-radius: 50%;
                background: {status_color};
                box-shadow: 0 0 0 2px rgba(0, 0, 0, 0.55);
            }}
            """

        game_button_css.append(
            f"""
            .st-key-open_game_{css_appid} button {{
                width: 100% !important;
                min-height: 0 !important;
                height: auto !important;
                aspect-ratio: 460 / 215 !important;
                padding: 0 !important;
                border: 0 !important;
                border-radius: 8px !important;
                background-image: url("{css_image_url}"), url("{cover_fallback_url}") !important;
                background-size: cover, cover !important;
                background-position: center, center !important;
                background-repeat: no-repeat !important;
                color: transparent !important;
                font-size: 0 !important;
                box-shadow: none !important;
                overflow: hidden !important;
                position: relative;
            }}

            .st-key-open_game_{css_appid} button p {{
                font-size: 0 !important;
                color: transparent !important;
            }}

            .st-key-open_game_{css_appid} button:hover {{
                filter: brightness(1.06);
            }}

            {hours_pill_css}

            {status_dot_css}
            """
        )

    list_mode_css = ""

    if view_mode == "List":
        # Denser rows: pull them closer together and compact the
        # status selector (a react-aria combobox: input padding and
        # font set its height). Scoped to rows containing a list
        # thumbnail, so toolbar and grid never change.
        list_mode_css = """
        [class*="st-key-list_row_"] {
            margin-top: -10px !important;
        }

        [class*="st-key-list_row_"]:nth-child(odd) {
            background: rgba(199, 213, 224, 0.03);
            border-radius: 6px;
        }

        div[data-testid="stHorizontalBlock"]:has([class*="st-key-list_cover_"]):hover {
            background: rgba(102, 192, 244, 0.05);
            border-radius: 8px;
        }

        div[data-testid="stHorizontalBlock"]:has([class*="st-key-list_cover_"]) div[data-testid="stMarkdownContainer"] p {
            margin: 0 !important;
            font-size: 0.92rem !important;
        }

        div[data-testid="stHorizontalBlock"]:has([class*="st-key-list_cover_"]) div[data-testid="stSelectbox"] .react-aria-ComboBox,
        div[data-testid="stHorizontalBlock"]:has([class*="st-key-list_cover_"]) div[data-testid="stSelectbox"] [role="group"],
        div[data-testid="stHorizontalBlock"]:has([class*="st-key-list_cover_"]) div[data-testid="stSelectbox"] input,
        div[data-testid="stHorizontalBlock"]:has([class*="st-key-list_cover_"]) div[data-testid="stSelectbox"] button {
            height: auto !important;
            min-height: 0 !important;
        }

        div[data-testid="stHorizontalBlock"]:has([class*="st-key-list_cover_"]) div[data-testid="stSelectbox"] input {
            padding-top: 4px !important;
            padding-bottom: 4px !important;
            font-size: 0.8rem !important;
            line-height: 1.3 !important;
        }

        div[data-testid="stHorizontalBlock"]:has([class*="st-key-list_cover_"]) div[data-testid="stSelectbox"] button {
            padding-top: 0 !important;
            padding-bottom: 0 !important;
        }

        [class*="st-key-list_row_"] div[data-testid="stColumn"] {
            display: flex !important;
            flex-direction: column !important;
            justify-content: center !important;
        }

        /* Streamlit gives every markdown container a -16px
           bottom margin; inside list rows it collapses the
           height chain and pushes text below the row's
           center. Neutralize it, let the column blocks fill
           their column, and center their content. */

        [class*="st-key-list_row_"] div[data-testid="stMarkdownContainer"] {
            margin: 0 !important;
        }

        [class*="st-key-list_row_"] div[data-testid="stColumn"] > div {
            height: 100% !important;
            justify-content: center !important;
        }

        /* The collapsed "Status" label still reserves a row
           of space; removing it keeps rows this compact. */

        [class*="st-key-list_row_"] div[data-testid="stSelectbox"] label {
            display: none !important;
        }
        """

    st.markdown(
        "<style>"
        + list_mode_css
        + "".join(game_button_css)
        + "</style>",
        unsafe_allow_html=True
    )

    # -------------------------------------------------
    # Gallery
    # -------------------------------------------------

    if view_mode == "List":

        for _, game in gallery_df.iterrows():

            appid = int(
                game["AppID"]
            )

            with st.container(
                key=f"list_row_{appid}"
            ):

                (
                    review_chip,
                    story_chip,
                    extras_chip,
                    genre_text,
                ) = list_chips_by_appid.get(
                    appid,
                    (None, None, None, "")
                )

                (
                    cover_col,
                    name_col,
                    genre_col,
                    review_col,
                    length_col,
                    hours_col,
                    status_pick_col,
                ) = st.columns(
                    [
                        0.3,
                        1.55,
                        1.0,
                        0.42,
                        1.35,
                        0.35,
                        0.9,
                    ],
                    gap="small",
                    vertical_alignment="center"
                )

                # -----------------------------
                # Clickable cover thumbnail
                # -----------------------------

                with cover_col:

                    st.button(
                        f"Open {game['Game']}, "
                        f"{float(game['Hours']):.1f} hours played",
                        key=f"list_cover_{appid}",
                        width="stretch",
                        on_click=open_game_dialog,
                        args=(appid,)
                    )

                # -----------------------------
                # Name
                # -----------------------------

                with name_col:

                    st.markdown(
                        f"**{shorten_game_title(game['Game'])}**"
                    )

                # -----------------------------
                # Genres
                # -----------------------------

                with genre_col:

                    if genre_text:
                        st.markdown(
                            '<div style="'
                            'color: #7b8fa3;'
                            'font-size: 0.8rem;'
                            'white-space: nowrap;'
                            'overflow: hidden;'
                            'text-overflow: ellipsis;'
                            f'">{html_escape(genre_text)}</div>',
                            unsafe_allow_html=True
                        )

                # -----------------------------
                # Review chip in its own cell;
                # both HLTB lengths share one
                # cell so they sit together.
                # Right edges align across rows.
                # -----------------------------

                with review_col:

                    _list_chip_cell(review_chip)

                with length_col:

                    _list_chip_cell(
                        story_chip,
                        extras_chip
                    )

                # -----------------------------
                # Hours
                # -----------------------------

                with hours_col:

                    hours_value = float(game["Hours"])

                    if hours_value > 0:
                        st.markdown(
                            '<div style="text-align: right;">'
                            '<span style="'
                            'color: #c7d5e0;'
                            'font-size: 0.85rem;'
                            'font-weight: 600;'
                            '">'
                            f'{hours_value:.1f} h'
                            '</span></div>',
                            unsafe_allow_html=True
                        )
                    else:
                        st.markdown(
                            '<div style="text-align: right;">'
                            '<span style="'
                            'color: #5c6f82;'
                            'font-size: 0.85rem;'
                            '">&mdash;</span></div>',
                            unsafe_allow_html=True
                        )

                # -----------------------------
                # Quick status
                # -----------------------------

                with status_pick_col:

                    _quick_status_selectbox(game)

    else:

        for start in range(
            0,
            len(gallery_df),
            GAMES_PER_ROW
        ):

            row_games = gallery_df.iloc[
                start:
                start + GAMES_PER_ROW
            ]

            columns = st.columns(
                GAMES_PER_ROW
            )

            for column, (_, game) in zip(
                columns,
                row_games.iterrows()
            ):

                with column:

                    appid = int(
                        game["AppID"]
                    )

                    # ---------------------------------
                    # Smooth clickable banner
                    # ---------------------------------

                    st.button(
                        f"Open {game['Game']}, "
                        f"{float(game['Hours']):.1f} hours played",
                        key=f"open_game_{appid}",
                        width="stretch",
                        on_click=open_game_dialog,
                        args=(appid,)
                    )

                    # ---------------------------------
                    # Name
                    # ---------------------------------

                    display_name = shorten_game_title(
                        game["Game"]
                    )

                    st.markdown(
                        f"**{display_name}**"
                    )

                    # ---------------------------------
                    # Quick status
                    # ---------------------------------

                    _quick_status_selectbox(game)

    # -------------------------------------------------
    # Compact navigation (bottom)
    # -------------------------------------------------

    _render_gallery_pagination(
        total_results=total_results,
        current_page=current_page,
        total_pages=total_pages,
        position="bottom",
        metadata_only=metadata_only,
        hltb_metadata_only=hltb_metadata_only,
        library_df=df,
        metadata_unavailable_appids=metadata_unavailable_appids,
    )

    # -------------------------------------------------
    # Discreet metadata-unavailable view
    # -------------------------------------------------

    if (
        not metadata_only
        and not hltb_metadata_only
        and (
            metadata_unavailable_count > 0
            or hltb_metadata_unavailable_count > 0
        )
    ):
        metadata_links = []

        if metadata_unavailable_count > 0:
            metadata_links.append(
                (
                    "[Games Without Steam Metadata "
                    f"({metadata_unavailable_count})]"
                    "(?metadata_view=steam)"
                )
            )

        if hltb_metadata_unavailable_count > 0:
            metadata_links.append(
                (
                    "[Games Without HLTB Metadata "
                    f"({hltb_metadata_unavailable_count})]"
                    "(?metadata_view=hltb)"
                )
            )

        st.markdown(" · ".join(metadata_links))
