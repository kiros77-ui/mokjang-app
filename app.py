import json
from datetime import datetime
import gspread
from google.oauth2.service_account import Credentials
import pandas as pd
import streamlit as st

# ---------------------------------------------------------
# 1. 페이지 및 기본 배점·초기 비밀번호 설정
# ---------------------------------------------------------
st.set_page_config(
    page_title="목장예배 및 성경통독 관리 시스템",
    page_icon="⛪",
    layout="wide",
)

INIT_PIN = "1111"  # 모든 목장의 공통 초기 비밀번호 (4자리 숫자)

SCORE_WEIGHTS = {
    "dawn": 2.0,
    "cell": 5.0,
    "sun_pm": 5.0,
    "wed": 5.0,
    "fri": 5.0,
    "max_per_person": 30.0,
    "bible_per_10": 1.0,
    "new_member_per_person": 50.0,  # 새가족 1명당 50점
    "leader_edu_fixed": 3.0,  # 인도자 교육 참석 시 3점 고정
}

SPREADSHEET_NAME = "목장예배 보고서 및 출석·성경통독 점수 집계표"


# ---------------------------------------------------------
# 2. 구글 시트 연동 함수 (60초 캐싱으로 429 읽기 한도 초과 방지)
# ---------------------------------------------------------
@st.cache_resource
def get_gspread_client():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    if "gcp_service_account" in st.secrets:
        creds = Credentials.from_service_account_info(
            st.secrets["gcp_service_account"], scopes=scopes
        )
    else:
        creds = Credentials.from_service_account_file(
            "service_account.json", scopes=scopes
        )
    return gspread.authorize(creds)


@st.cache_resource
def get_worksheets():
    client = get_gspread_client()
    sh = client.open(SPREADSHEET_NAME)

    try:
        ws_acc = sh.worksheet("목장계정")
    except gspread.WorksheetNotFound:
        ws_acc = sh.add_worksheet(title="목장계정", rows=60, cols=5)
        ws_acc.append_row(["목장명", "목자명", "PIN", "재적인원"])
        default_rows = [
            [f"{i}목장", f"{i}목자", INIT_PIN, 5] for i in range(1, 54)
        ]
        ws_acc.append_rows(default_rows)

    try:
        ws_rec = sh.worksheet("주간제출기록")
    except gspread.WorksheetNotFound:
        ws_rec = sh.add_worksheet(title="주간제출기록", rows=1000, cols=18)
        ws_rec.append_row([
            "제출일시",
            "보고주차",
            "목장명",
            "재적인원",
            "새벽합계",
            "목장합계",
            "주일저녁합계",
            "수요합계",
            "금요합계",
            "예배출석총점",
            "예배환산점수",
            "성경총장수",
            "성경통독점수",
            "새가족가산점",
            "교육가산점",
            "최종종합점수",
            "목원상세JSON",
        ])

    return ws_acc, ws_rec


@st.cache_data(ttl=60)
def fetch_all_records():
    ws_acc, ws_rec = get_worksheets()
    df_acc = pd.DataFrame(ws_acc.get_all_records())
    df_rec = pd.DataFrame(ws_rec.get_all_records())
    return df_acc, df_rec


try:
    ws_acc, ws_rec = get_worksheets()
    df_acc, df_rec = fetch_all_records()
except Exception as e:
    st.error(
        "구글 시트 연결이 일시적으로 지연되었습니다. 1분 후 새로고침(F5)을"
        f" 눌러주세요.\n오류 내용: {e}"
    )
    st.stop()

is_admin_mode = st.query_params.get("mode", "") == "admin"

# =========================================================
# 화면 B: 관리자 실시간 집계표 (?mode=admin 전용)
# =========================================================
if is_admin_mode:
    col_title, col_refresh = st.columns([4, 1])
    with col_title:
        st.title("📊 관리자 실시간 환산 점수 대시보드")
    with col_refresh:
        st.write("")
        if st.button("🔄 최신 데이터 새로고침", use_container_width=True):
            fetch_all_records.clear()
            st.rerun()

    real_admin_pw = st.secrets.get("admin_password", "admin1234")
    admin_pw = st.text_input("관리자 비밀번호 입력", type="password")

    if not admin_pw:
        st.info("관리자 비밀번호를 입력해 주세요.")
        st.stop()
    elif admin_pw != real_admin_pw:
        st.error("비밀번호가 일치하지 않습니다.")
        st.stop()

    if df_rec.empty:
        st.info("아직 제출된 주간 보고서가 없습니다.")
        st.stop()

    weeks = sorted(df_rec["보고주차"].unique().tolist(), reverse=True)
    target_week = st.selectbox("조회할 보고 주차 선택", weeks)

    week_df = df_rec[df_rec["보고주차"] == target_week].copy()
    latest_df = week_df.drop_duplicates(subset=["목장명"], keep="last").copy()
    latest_df = latest_df.sort_values(
        by="최종종합점수", ascending=False
    ).reset_index(drop=True)
    latest_df.index = latest_df.index + 1
    latest_df.index.name = "순위"

    submitted_count = len(latest_df)
    total_mokjang = len(df_acc)
    avg_final = round(latest_df["최종종합점수"].mean(), 1)
    total_bible = int(latest_df["성경총장수"].sum())
    top_mokjang = latest_df.iloc[0]["목장명"]

    k1, k2, k3, k4 = st.columns(4)
    k1.metric(
        "제출 완료 목장",
        f"{submitted_count} / {total_mokjang}개",
        f"미제출 {total_mokjang - submitted_count}개",
    )
    k2.metric("전체 평균 종합점수", f"{avg_final} 점")
    k3.metric("금주 전체 성경통독", f"{total_bible:,} 장")
    k4.metric(
        "현재 1위 목장",
        top_mokjang,
        f"{latest_df.iloc[0]['최종종합점수']} 점",
    )

    st.divider()
    tab1, tab2, tab3 = st.tabs([
        "🏆 전체 순위 및 환산 점수표",
        "🚨 미제출 목장 확인",
        "🔗 목장별 전용 링크 및 PIN 현황",
    ])

    with tab1:
        display_cols = [
            "목장명",
            "재적인원",
            "새벽합계",
            "목장합계",
            "주일저녁합계",
            "수요합계",
            "금요합계",
            "예배환산점수",
            "성경총장수",
            "성경통독점수",
            "새가족가산점",
            "교육가산점",
            "최종종합점수",
            "제출일시",
        ]
        st.dataframe(latest_df[display_cols], use_container_width=True)

        csv_data = latest_df[display_cols].to_csv(index=True).encode("utf-8-sig")
        st.download_button(
            label="📥 엑셀(CSV) 파일로 다운로드",
            data=csv_data,
            file_name=f"목장점수집계_{target_week}.csv",
            mime="text/csv",
        )

    with tab2:
        submitted_set = set(latest_df["목장명"])
        missing_df = df_acc[~df_acc["목장명"].isin(submitted_set)][
            ["목장명", "목자명", "재적인원"]
        ]
        st.write(f"**미제출 목장 목록 (총 {len(missing_df)}개 목장)**")
        st.dataframe(missing_df, use_container_width=True, hide_index=True)

    with tab3:
        st.info(
            "초기 비밀번호(PIN)가 그대로인 목장은 '미변경'으로 표시됩니다. 필요 시"
            " 개별 링크를 복사해 전달하세요."
        )
        base_url = st.text_input(
            "배포된 앱 기본 주소 입력 (예: https://mychurch-mokjang.streamlit.app)",
            value="https://본인앱주소.streamlit.app",
        )
        link_df = df_acc[["목장명", "목자명", "PIN"]].copy()
        link_df["PIN 상태"] = link_df["PIN"].apply(
            lambda p: (
                "미변경(초기값)"
                if str(p).strip().zfill(4) == INIT_PIN
                else "변경완료"
            )
        )
        link_df["전용 접속 링크"] = link_df["목장명"].apply(
            lambda x: f"{base_url.rstrip('/')}/?mokjang={x}"
        )
        st.dataframe(link_df, use_container_width=True, hide_index=True)

# =========================================================
# 화면 A: 목장 인도자 점수 입력 (기본 화면)
# =========================================================
else:
    st.title("⛪ 주간 목장예배 & 성경통독 보고")
    st.caption(
        "목장을 선택하고 4자리 비밀번호(PIN)를 입력한 뒤 이번 주 기록을 제출해"
        " 주세요."
    )

    mokjang_list = df_acc["목장명"].tolist()
    url_mokjang = st.query_params.get("mokjang", "")
    default_idx = (
        mokjang_list.index(url_mokjang) if url_mokjang in mokjang_list else 0
    )

    col1, col2, col3 = st.columns([1.2, 1, 1.2])
    with col1:
        selected_mokjang = st.selectbox(
            "목장 선택", mokjang_list, index=default_idx
        )
    with col2:
        pin_input = st.text_input(
            "비밀번호 (PIN 4자리)", type="password", max_chars=4
        )
    with col3:
        week_label = st.text_input("보고 주차", value="2026년 12월 4주차")

    mokjang_row_idx = df_acc[df_acc["목장명"] == selected_mokjang].index[0]
    mokjang_info = df_acc.iloc[mokjang_row_idx]
    correct_pin = str(mokjang_info["PIN"]).strip().zfill(4)

    if not pin_input:
        st.info("👆 비밀번호(PIN)를 입력하면 다음 단계가 열립니다.")
        st.stop()
    elif pin_input != correct_pin:
        st.error("비밀번호(PIN)가 일치하지 않습니다. 관리자에게 문의하세요.")
        st.stop()

    # 초기 비밀번호(INIT_PIN) 그대로일 경우: 새 비밀번호 변경 강제
    if correct_pin == INIT_PIN:
        st.warning(
            f"🔒 **{selected_mokjang}**은 현재 초기 비밀번호를 사용 중입니다."
            " 보안을 위해 먼저 새 비밀번호 4자리를 설정해 주세요."
        )
        p1, p2, p3 = st.columns([1, 1, 1])
        with p1:
            first_pin1 = st.text_input(
                "새 비밀번호 (숫자 4자리)",
                type="password",
                max_chars=4,
                key="first_pin1",
            )
        with p2:
            first_pin2 = st.text_input(
                "새 비밀번호 확인",
                type="password",
                max_chars=4,
                key="first_pin2",
            )
        with p3:
            st.write("")
            st.write("")
            if st.button(
                "새 비밀번호 저장 및 시작",
                type="primary",
                use_container_width=True,
            ):
                if len(first_pin1) != 4 or not first_pin1.isdigit():
                    st.warning("비밀번호는 반드시 숫자 4자리로 입력해 주세요.")
                elif first_pin1 == INIT_PIN:
                    st.warning(
                        f"초기 비밀번호({INIT_PIN})와 다른 새로운 4자리 숫자를"
                        " 입력해 주세요."
                    )
                elif first_pin1 != first_pin2:
                    st.error("두 비밀번호가 일치하지 않습니다.")
                else:
                    sheet_row_num = int(mokjang_row_idx) + 2
                    ws_acc.update_cell(sheet_row_num, 3, first_pin1)
                    fetch_all_records.clear()  # 변경된 PIN 즉시 반영을 위해 캐시 초기화
                    st.success(
                        "🎉 새 비밀번호가 등록되었습니다! 위 '비밀번호 (PIN 4자리)'"
                        " 칸에 방금 설정한 새 비밀번호를 입력하시면 바로 보고서"
                        " 화면이 열립니다."
                    )
        st.stop()

    st.success(
        f"✅ **{selected_mokjang}** ({mokjang_info['목자명']} 목자님)"
        " 인증되었습니다."
    )

    with st.expander("🔑 내 목장 비밀번호(PIN) 변경하기"):
        st.caption("비밀번호를 다른 숫자 4자리로 변경할 수 있습니다.")
        p1, p2, p3 = st.columns([1, 1, 1])
        with p1:
            new_pin1 = st.text_input(
                "새 비밀번호 (숫자 4자리)",
                type="password",
                max_chars=4,
                key="new_pin1",
            )
        with p2:
            new_pin2 = st.text_input(
                "새 비밀번호 확인",
                type="password",
                max_chars=4,
                key="new_pin2",
            )
        with p3:
            st.write("")
            st.write("")
            if st.button("비밀번호 저장", use_container_width=True):
                if len(new_pin1) != 4 or not new_pin1.isdigit():
                    st.warning("비밀번호는 반드시 숫자 4자리로 입력해 주세요.")
                elif new_pin1 == INIT_PIN:
                    st.warning(
                        f"초기 비밀번호({INIT_PIN})는 사용할 수 없습니다. 다른"
                        " 숫자를 입력해 주세요."
                    )
                elif new_pin1 != new_pin2:
                    st.error("두 비밀번호가 일치하지 않습니다.")
                else:
                    sheet_row_num = int(mokjang_row_idx) + 2
                    ws_acc.update_cell(sheet_row_num, 3, new_pin1)
                    fetch_all_records.clear()  # 변경된 PIN 즉시 반영
                    st.success(
                        f"🎉 {selected_mokjang}의 비밀번호가 변경되었습니다!"
                        " 다음 접속 때부터 새 비밀번호를 입력해 주세요."
                    )

    # ---------------------------------------------------------
    # 1. 목장 인원 및 특별 가산점 (새가족 1명당 50점 / 교육 참석 3점 고정)
    # ---------------------------------------------------------
    st.subheader("1. 목장 인원 및 특별 가산점")
    c1, c2, c3 = st.columns(3)
    with c1:
        member_count = st.number_input(
            "현재 재적 인원 (명)",
            min_value=1,
            max_value=20,
            value=int(mokjang_info["재적인원"]),
        )
    with c2:
        new_member_count = st.number_input(
            f"새가족 수 (명) — 1명당 {int(SCORE_WEIGHTS['new_member_per_person'])}점",
            min_value=0,
            max_value=20,
            step=1,
            value=0,
        )
        bonus_new = (
            float(new_member_count) * SCORE_WEIGHTS["new_member_per_person"]
        )
    with c3:
        st.write("")
        st.write("")
        edu_attended = st.checkbox(
            f"인도자 교육 참석 (+{int(SCORE_WEIGHTS['leader_edu_fixed'])}점 고정)",
            value=False,
        )
        bonus_edu = SCORE_WEIGHTS["leader_edu_fixed"] if edu_attended else 0.0

    st.subheader("2. 목원별 출석 횟수 및 성경 읽은 장수")
    st.caption(
        "새벽예배는 0~5회, 나머지 예배는 0 또는 1회로 입력해 주세요. (성명"
        " 수정 시 다음 주에도 그대로 유지됩니다)"
    )

    prev_members = []
    if not df_rec.empty:
        prev_sub = df_rec[df_rec["목장명"] == selected_mokjang]
        if not prev_sub.empty:
            try:
                prev_members = json.loads(prev_sub.iloc[-1]["목원상세JSON"])
            except Exception:
                prev_members = []

    init_rows = []
    for idx in range(member_count):
        if idx < len(prev_members):
            pm = prev_members[idx]
            row_item = {
                "성명": pm.get("성명", f"목원{idx+1}"),
                "새벽(0~5)": int(pm.get("새벽(0~5)", 0)),
                "목장(0~1)": int(pm.get("목장(0~1)", 1)),
                "주일저녁(0~1)": int(pm.get("주일저녁(0~1)", 0)),
                "수요(0~1)": int(pm.get("수요(0~1)", 0)),
                "금요(0~1)": int(pm.get("금요(0~1)", 0)),
                "성경(장수)": int(pm.get("성경(장수)", 0)),
            }
            init_rows.append(row_item)
        else:
            default_name = mokjang_info["목자명"] if idx == 0 else f"목원{idx+1}"
            row_item = {
                "성명": default_name,
                "새벽(0~5)": 0,
                "목장(0~1)": 1,
                "주일저녁(0~1)": 0,
                "수요(0~1)": 0,
                "금요(0~1)": 0,
                "성경(장수)": 0,
            }
            init_rows.append(row_item)

    input_df = pd.DataFrame(init_rows)

    edited_df = st.data_editor(
        input_df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "성명": st.column_config.TextColumn("목원 성명", required=True),
            "새벽(0~5)": st.column_config.NumberColumn(
                "새벽(0~5)", min_value=0, max_value=5, step=1
            ),
            "목장(0~1)": st.column_config.NumberColumn(
                "목장(0~1)", min_value=0, max_value=1, step=1
            ),
            "주일저녁(0~1)": st.column_config.NumberColumn(
                "주일저녁(0~1)", min_value=0, max_value=1, step=1
            ),
            "수요(0~1)": st.column_config.NumberColumn(
                "수요(0~1)", min_value=0, max_value=1, step=1
            ),
            "금요(0~1)": st.column_config.NumberColumn(
                "금요(0~1)", min_value=0, max_value=1, step=1
            ),
            "성경(장수)": st.column_config.NumberColumn(
                "성경 읽은 장수", min_value=0, max_value=2000, step=1
            ),
        },
    )

    sum_dawn = int(edited_df["새벽(0~5)"].sum())
    sum_cell = int(edited_df["목장(0~1)"].sum())
    sum_sun = int(edited_df["주일저녁(0~1)"].sum())
    sum_wed = int(edited_df["수요(0~1)"].sum())
    sum_fri = int(edited_df["금요(0~1)"].sum())
    sum_bible = int(edited_df["성경(장수)"].sum())

    worship_raw_score = (
        sum_dawn * SCORE_WEIGHTS["dawn"]
        + sum_cell * SCORE_WEIGHTS["cell"]
        + sum_sun * SCORE_WEIGHTS["sun_pm"]
        + sum_wed * SCORE_WEIGHTS["wed"]
        + sum_fri * SCORE_WEIGHTS["fri"]
    )
    max_worship_score = member_count * SCORE_WEIGHTS["max_per_person"]
    worship_100_score = (
        round((worship_raw_score / max_worship_score) * 100, 1)
        if max_worship_score > 0
        else 0.0
    )
    bible_score = round((sum_bible / 10.0) * SCORE_WEIGHTS["bible_per_10"], 1)
    total_final_score = round(
        worship_100_score + bible_score + bonus_new + bonus_edu, 1
    )

    st.divider()
    st.subheader("3. 자동 환산 점수 미리보기")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric(
        "예배 환산점수 (100점 만점)",
        f"{worship_100_score} 점",
        f"원점수 {int(worship_raw_score)}/{int(max_worship_score)}",
    )
    m2.metric("성경통독 점수", f"{bible_score} 점", f"총 {sum_bible}장")
    m3.metric(
        "특별 가산점",
        f"{int(bonus_new + bonus_edu)} 점",
        f"새가족 {new_member_count}명({int(bonus_new)}점) + 교육 {int(bonus_edu)}점",
    )
    m4.metric("🏆 최종 종합점수", f"{total_final_score} 점")

    if st.button(
        "🚀 구글 시트에 최종 제출하기", type="primary", use_container_width=True
    ):
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        members_json = edited_df.to_json(orient="records", force_ascii=False)

        new_row = [
            now_str,
            week_label,
            selected_mokjang,
            member_count,
            sum_dawn,
            sum_cell,
            sum_sun,
            sum_wed,
            sum_fri,
            worship_raw_score,
            worship_100_score,
            sum_bible,
            bible_score,
            bonus_new,
            bonus_edu,
            total_final_score,
            members_json,
        ]
        ws_rec.append_row(new_row)
        if int(mokjang_info["재적인원"]) != member_count:
            ws_acc.update_cell(int(mokjang_row_idx) + 2, 4, member_count)

        fetch_all_records.clear()  # 방금 제출한 기록이 즉시 반영되도록 캐시 초기화
        st.balloons()
        st.success(
            f"✅ {selected_mokjang}의 [{week_label}] 보고서가 구글 시트에"
            " 성공적으로 반영되었습니다!"
        )
