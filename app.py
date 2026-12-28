import json
from datetime import datetime, timedelta, timezone
import gspread
from google.oauth2.service_account import Credentials
import pandas as pd
import streamlit as st

# ---------------------------------------------------------
# 1. 페이지 및 기본 배점·초기 비밀번호 설정
# ---------------------------------------------------------
st.set_page_config(
    page_title="주간 목장 보고",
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


def get_current_week_label():
    """한국 시간(KST) 기준 일요일~토요일 주간 단위로 현재 보고 주차 계산"""
    kst = timezone(timedelta(hours=9))
    now = datetime.now(kst)
    days_until_sat = (5 - now.weekday()) % 7
    saturday_of_week = now + timedelta(days=days_until_sat)
    first_day = saturday_of_week.replace(day=1)
    first_sun_offset = (first_day.weekday() + 1) % 7
    week_num = (saturday_of_week.day + first_sun_offset - 1) // 7 + 1
    return f"{saturday_of_week.year}년 {saturday_of_week.month}월 {week_num}주차"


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
        ws_acc = sh.add_worksheet(title="목장계정", rows=60, cols=35)
        headers = ["목장명", "목자명", "PIN", "재적인원"] + [
            f"목원{i}" for i in range(1, 31)
        ]
        ws_acc.append_row(headers)
        default_rows = [
            [f"{i}목장", f"{i}목자", INIT_PIN, 5] for i in range(1, 54)
        ]
        ws_acc.append_rows(default_rows)

    try:
        ws_rec = sh.worksheet("주간제출기록")
    except gspread.WorksheetNotFound:
        ws_rec = sh.add_worksheet(title="주간제출기록", rows=1000, cols=20)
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
            "이번주예배장소",
            "다음주예배장소",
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

    tab1, tab2, tab3, tab4 = st.tabs([
        "🏆 전체 순위 및 환산 점수표",
        "🚨 미제출 목장 확인",
        "👥 목장별 재적 인원 관리",
        "🔗 목장별 전용 링크 및 PIN 현황",
    ])

    with tab1:
        if df_rec.empty:
            st.info("아직 제출된 주간 보고서가 없습니다.")
        else:
            weeks = sorted(df_rec["보고주차"].unique().tolist(), reverse=True)
            target_week = st.selectbox("조회할 보고 주차 선택", weeks)

            week_df = df_rec[df_rec["보고주차"] == target_week].copy()
            latest_df = week_df.drop_duplicates(
                subset=["목장명"], keep="last"
            ).copy()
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
            base_cols = [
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
                "이번주예배장소",
                "다음주예배장소",
                "제출일시",
            ]
            display_cols = [c for c in base_cols if c in latest_df.columns]
            st.dataframe(latest_df[display_cols], use_container_width=True)

            csv_data = (
                latest_df[display_cols].to_csv(index=True).encode("utf-8-sig")
            )
            st.download_button(
                label="📥 엑셀(CSV) 파일로 다운로드",
                data=csv_data,
                file_name=f"목장점수집계_{target_week}.csv",
                mime="text/csv",
            )

    with tab2:
        if df_rec.empty:
            st.info("아직 제출된 주간 보고서가 없습니다.")
        else:
            weeks_m = sorted(df_rec["보고주차"].unique().tolist(), reverse=True)
            target_week_m = st.selectbox(
                "미제출 조회 주차 선택", weeks_m, key="missing_week"
            )
            week_df_m = df_rec[df_rec["보고주차"] == target_week_m]
            submitted_set = set(week_df_m["목장명"])
            missing_df = df_acc[~df_acc["목장명"].isin(submitted_set)][
                ["목장명", "목자명", "재적인원"]
            ]
            st.write(f"**미제출 목장 목록 (총 {len(missing_df)}개 목장)**")
            st.dataframe(missing_df, use_container_width=True, hide_index=True)

    with tab3:
        st.info(
            "목장 인도자 화면에서는 재적 인원이 잠금 처리되어 있으며, 이곳에서"
            " 관리자만 각 목장의 재적 인원과 목원 명단을 수정할 수 있습니다."
        )
        manage_mokjang = st.selectbox(
            "인원을 수정할 목장 선택",
            df_acc["목장명"].tolist(),
            key="manage_mokjang_select",
        )
        m_idx = df_acc[df_acc["목장명"] == manage_mokjang].index[0]
        m_info = df_acc.iloc[m_idx]
        sheet_row = int(m_idx) + 2

        extra_cols = [
            c
            for c in df_acc.columns
            if c not in ["
