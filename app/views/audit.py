"""Audit page: recorded suitability assessments and the integrity check of the log."""

import streamlit as st

import loaders
import state
from asesor_core.common.paths import PROJECT_ROOT
from asesor_core.suitability.audit import (
    AUDIT_ANCHOR_PATH,
    AUDIT_LOG_PATH,
    AuditError,
    load_audit_key,
    read_entries,
    verify_chain,
)
from state import t

lang = state.get_language()


def client_label(client_id: object) -> str:
    client = loaders.example_client(client_id)
    return client.label.get(lang) if client else t("audit.page.other_client", id=client_id)


st.title(t("nav.audit"))
st.write(t("audit.page.intro"))
st.caption(
    t(
        "audit.page.files",
        log=AUDIT_LOG_PATH.relative_to(PROJECT_ROOT).as_posix(),
        anchor=AUDIT_ANCHOR_PATH.relative_to(PROJECT_ROOT).as_posix(),
    )
)

entries = read_entries()
if not entries:
    st.info(t("audit.page.empty"))
else:
    st.dataframe(
        [
            {
                t("audit.page.column.seq"): entry.seq,
                t("audit.page.column.timestamp"): entry.timestamp[:19].replace("T", " "),
                # Short columns first so the result stays visible in a narrow window;
                # the long client label goes last.
                t("audit.page.column.profile"): t(
                    f"suitability.profile_level.{entry.profile.level}"
                ),
                t("audit.page.column.status"): t(f"suitability.status_short.{entry.status.value}"),
                t("audit.page.column.inconsistencies"): ", ".join(entry.inconsistencies),
                t("audit.page.column.hash"): entry.hash[:12] + "…",
                t("audit.page.column.client"): client_label(entry.client_id),
            }
            for entry in entries
        ],
        hide_index=True,
        width="stretch",
    )

if st.button(t("audit.page.verify"), type="primary"):
    try:
        key = load_audit_key()
    except AuditError:
        st.error(t("audit.key_missing"))
    else:
        result = verify_chain(key=key)
        if result.is_valid:
            st.success(t("audit.valid", entries=result.entries))
        else:
            st.error(t("audit.invalid", problems=len(result.problems)))
            st.markdown(
                "\n".join(
                    "- "
                    + t(
                        f"audit.problem.{problem.kind.value}",
                        seq=problem.seq if problem.seq is not None else "—",
                        line=problem.line if problem.line is not None else "—",
                    )
                    for problem in result.problems
                )
            )
