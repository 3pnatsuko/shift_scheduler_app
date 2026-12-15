import streamlit as st
import pandas as pd
from ortools.sat.python import cp_model

st.set_page_config(page_title="AP Shift Maker", layout="wide")
st.title("AP Shift Maker")

# =========================================================
# 定数
# =========================================================
HOURS = list(range(24))
HCOLS = [f"{h:02d}" for h in HOURS]

MAX_WORK_HOURS = 10      # 1人あたり最大勤務時間
MAX_BLOCKS = 3           # 1人あたり最大勤務ブロック数
MAX_CONSECUTIVE = 6      # 最大連続勤務（5〜22時の範囲）
LUNCH = [11, 12, 13]     # 昼食休憩の対象時間
DINNER = [17, 18, 19, 20]  # 夕食休憩の対象時間

W_BALANCE = 50           # 勤務時間の均等化（重み）
W_PREFER = 20            # 勤務希望の採用（重み）
SOLVER_SEC = 10

OPT_BLANK, OPT_WORK, OPT_BREAK, OPT_FIX = "", "勤務希望", "休憩", "固定"
OPTIONS = [OPT_BLANK, OPT_WORK, OPT_BREAK, OPT_FIX]

st.session_state.setdefault("grid_ver", 0)
st.session_state.setdefault("result", None)


# =========================================================
# ユーティリティ
# =========================================================
def clean_names(raw):
    """空欄・重複を補正したスタッフ名リストを返す"""
    out, seen = [], set()
    for i, n in enumerate(raw):
        n = (str(n).strip() if n else "") or f"スタッフ{i + 1}"
        base, k = n, 2
        while n in seen:
            n = f"{base}_{k}"
            k += 1
        seen.add(n)
        out.append(n)
    return out


def sync_grid(n):
    """スタッフ人数に合わせて入力表を作り直す（既存入力は保持）"""
    old = st.session_state.get("grid")
    new = pd.DataFrame(OPT_BLANK, index=range(n), columns=HCOLS)
    if old is not None:
        m = min(len(old), n)
        new.iloc[:m, :] = old.iloc[:m, :].to_numpy()
    st.session_state.grid = new


def apply_preset(kind):
    """ナイト／半ナイト／クリアを選択中のスタッフ行に一括入力"""
    i = st.session_state.get("preset_idx", 0)
    grid = st.session_state.grid.copy()
    if i >= len(grid):
        return
    if kind == "clear":
        grid.iloc[i, :] = OPT_BLANK
    elif kind == "night":
        for h in HOURS:
            grid.iat[i, h] = OPT_WORK if (h in (22, 23) or h <= 6) else OPT_BREAK
    elif kind == "half":
        for h in HOURS:
            if h in (21, 22, 23):
                grid.iat[i, h] = OPT_WORK
            elif h <= 11:
                grid.iat[i, h] = OPT_BREAK
    st.session_state.grid = grid
    st.session_state.grid_ver += 1  # 表を作り直して反映


# =========================================================
# 入力画面
# =========================================================
num_staff = int(st.number_input("スタッフ人数", 1, 20, 8))

# --- スタッフ名 ---
names_saved = st.session_state.get("names", [])
names_saved = (
    names_saved + [f"スタッフ{i + 1}" for i in range(len(names_saved), num_staff)]
)[:num_staff]

with st.expander("スタッフ名の設定"):
    name_df = st.data_editor(
        pd.DataFrame({"名前": names_saved}),
        key=f"names_{num_staff}",
        hide_index=True,
        use_container_width=True,
    )
names = clean_names(name_df["名前"].tolist())
st.session_state.names = names

# --- 必要人数 ---
st.subheader("必要人数")
req_default = pd.DataFrame(
    [[1 if h <= 6 else 4 for h in HOURS]], columns=HCOLS, index=["人数"]
)
req_edit = st.data_editor(
    req_default,
    key="req",
    use_container_width=True,
    column_config={
        c: st.column_config.NumberColumn(c, min_value=0, max_value=20, step=1, width="small")
        for c in HCOLS
    },
)
required = {
    h: int(req_edit.iat[0, h]) if pd.notna(req_edit.iat[0, h]) else 0 for h in HOURS
}

# --- 希望入力 ---
st.subheader("希望入力")
st.caption("マスを選択して「勤務希望／休憩／固定」を選びます。休憩は絶対条件、勤務希望はできる限り反映、固定は②で確定します。")

sync_grid(num_staff)

p1, p2, p3, p4 = st.columns([2, 1, 1, 1])
p1.selectbox(
    "対象スタッフ",
    options=list(range(num_staff)),
    format_func=lambda i: names[i],
    key="preset_idx",
)
p2.button("🌙 ナイト", on_click=apply_preset, args=("night",), use_container_width=True)
p3.button("🌙 半ナイト", on_click=apply_preset, args=("half",), use_container_width=True)
p4.button("🧹 行をクリア", on_click=apply_preset, args=("clear",), use_container_width=True)

view = st.session_state.grid.copy()
view.index = names
grid_edit = st.data_editor(
    view,
    key=f"grid_{num_staff}_{st.session_state.grid_ver}",
    use_container_width=True,
    column_config={
        c: st.column_config.SelectboxColumn(c, options=OPTIONS, width="small")
        for c in HCOLS
    },
)
grid_now = grid_edit.reset_index(drop=True).fillna(OPT_BLANK)
st.session_state.grid = grid_now

# --- 色付きプレビュー ---
ABBR = {OPT_WORK: "勤", OPT_BREAK: "休", OPT_FIX: "固"}
COLORS = {
    OPT_WORK: "background-color:#F6A068",
    OPT_BREAK: "background-color:#9CC3F5",
    OPT_FIX: "background-color:#7FD08A",
}
with st.expander("入力プレビュー（色付き）", expanded=True):
    prev = grid_now.copy()
    prev.index = names
    st.dataframe(
        prev.style.map(lambda v: COLORS.get(v, "")).format(lambda v: ABBR.get(v, "")),
        use_container_width=True,
    )
    st.caption("🟠 勤務希望　🔵 休憩　🟢 固定")

# 入力を辞書化
work_in, break_in, fixed_in = {}, {}, {}
for si, s in enumerate(names):
    for h in HOURS:
        v = grid_now.iat[si, h] or OPT_BLANK
        work_in[(s, h)] = v == OPT_WORK
        break_in[(s, h)] = v == OPT_BREAK
        fixed_in[(s, h)] = v == OPT_FIX


# =========================================================
# 事前チェック（解なしの原因を先に検出）
# =========================================================
def diagnose(use_fix):
    msgs = []
    n = len(names)

    total_req = sum(required.values())
    if total_req > n * MAX_WORK_HOURS:
        msgs.append(
            f"必要人数の合計（{total_req}人・時間）が、全員の上限"
            f"（{n}人×{MAX_WORK_HOURS}時間＝{n * MAX_WORK_HOURS}）を超えています。"
        )

    for h in HOURS:
        avail = sum(1 for s in names if not break_in[(s, h)])
        if required[h] > avail:
            msgs.append(
                f"{h}時：必要{required[h]}人に対し、休憩希望を除くと勤務可能は{avail}人です。"
            )

    if use_fix:
        for h in HOURS:
            fixed_n = sum(1 for s in names if fixed_in[(s, h)])
            if fixed_n > required[h]:
                msgs.append(f"{h}時：固定勤務が{fixed_n}人で、必要人数{required[h]}人を超えています。")
        for s in names:
            fh = [h for h in HOURS if fixed_in[(s, h)]]
            if len(fh) > MAX_WORK_HOURS:
                msgs.append(f"{s}：固定勤務が{len(fh)}時間で、上限{MAX_WORK_HOURS}時間を超えています。")
            if all(fixed_in[(s, h)] for h in LUNCH):
                msgs.append(f"{s}：昼食休憩（11〜13時）が確保できません（全て固定勤務）。")
            if all(fixed_in[(s, h)] for h in DINNER):
                msgs.append(f"{s}：夕食休憩（17〜20時）が確保できません（全て固定勤務）。")
    return msgs


# =========================================================
# 最適化
# =========================================================
def solve_shift(use_fix):
    model = cp_model.CpModel()
    x = {(s, h): model.NewBoolVar(f"x_{s}_{h}") for s in names for h in HOURS}

    # --- 必要人数（完全一致） ---
    for h in HOURS:
        model.Add(sum(x[(s, h)] for s in names) == required[h])

    for s in names:
        # --- 休憩希望（絶対） ---
        for h in HOURS:
            if break_in[(s, h)]:
                model.Add(x[(s, h)] == 0)

        # --- 食事休憩 ---
        model.Add(sum(1 - x[(s, h)] for h in LUNCH) >= 1)
        model.Add(sum(1 - x[(s, h)] for h in DINNER) >= 1)

        # --- 単発休憩禁止（9, 14, 15, 16時） ---
        for h in [9, 14, 15, 16]:
            model.Add((1 - x[(s, h)]) <= (1 - x[(s, h - 1)]) + (1 - x[(s, h + 1)]))

        # --- 早番制約（6〜8時に勤務なら9時も勤務） ---
        early = model.NewBoolVar(f"early_{s}")
        model.AddMaxEquality(early, [x[(s, 6)], x[(s, 7)], x[(s, 8)]])
        model.Add(x[(s, 9)] == 1).OnlyEnforceIf(early)

        # --- 単発勤務禁止 ---
        for h in range(1, 23):
            model.Add(x[(s, h - 1)] + x[(s, h + 1)] >= x[(s, h)])

        # --- 連続勤務 最大6時間（5〜22時）：7時間窓の合計 <= 6 ---
        for start in range(5, 22 - MAX_CONSECUTIVE + 1):
            model.Add(
                sum(x[(s, h)] for h in range(start, start + MAX_CONSECUTIVE + 1))
                <= MAX_CONSECUTIVE
            )

        # --- 10時休憩なら11時も休憩 ---
        model.Add((1 - x[(s, 10)]) <= (1 - x[(s, 11)]))

        # --- 最大勤務時間 ---
        model.Add(sum(x[(s, h)] for h in HOURS) <= MAX_WORK_HOURS)

        # --- 勤務ブロック数 ---
        starts = []
        for h in HOURS:
            b = model.NewBoolVar(f"start_{s}_{h}")
            if h == 0:
                model.Add(b == x[(s, 0)])
            else:
                model.Add(b >= x[(s, h)] - x[(s, h - 1)])
                model.Add(b <= x[(s, h)])
                model.Add(b <= 1 - x[(s, h - 1)])
            starts.append(b)
        model.Add(sum(starts) <= MAX_BLOCKS)

        # --- 固定勤務 ---
        if use_fix:
            for h in HOURS:
                if fixed_in[(s, h)]:
                    model.Add(x[(s, h)] == 1)

    # --- 勤務時間の均等化（最大 − 最小 を最小化） ---
    total = {}
    for s in names:
        total[s] = model.NewIntVar(0, 24, f"total_{s}")
        model.Add(total[s] == sum(x[(s, h)] for h in HOURS))
    max_w = model.NewIntVar(0, 24, "max_w")
    min_w = model.NewIntVar(0, 24, "min_w")
    model.AddMaxEquality(max_w, list(total.values()))
    model.AddMinEquality(min_w, list(total.values()))

    prefer = sum(x[(s, h)] for s in names for h in HOURS if work_in[(s, h)])
    model.Minimize(W_BALANCE * (max_w - min_w) - W_PREFER * prefer)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = SOLVER_SEC
    solver.parameters.num_workers = 8
    solver.parameters.random_seed = 1  # 同じ入力なら同じ結果にする
    status = solver.Solve(model)

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        sch = pd.DataFrame(0, index=names, columns=HCOLS)
        for s in names:
            for h in HOURS:
                sch.loc[s, HCOLS[h]] = int(solver.Value(x[(s, h)]))
        label = "最適解" if status == cp_model.OPTIMAL else "解あり（時間内の最良解）"
        return {"schedule": sch, "label": label, "fixed": use_fix}

    if status == cp_model.INFEASIBLE:
        return {
            "errors": [
                "制約の組み合わせで成立しませんでした。次を確認してください。",
                "・休憩希望が特定の時間帯に集中していないか",
                "・必要人数が多すぎる（または少なすぎる）時間帯がないか",
                "・食事休憩、連続勤務6時間まで、単発勤務禁止、最大3ブロックとの兼ね合い",
            ]
        }
    return {"errors": [f"{SOLVER_SEC}秒以内に解を見つけられませんでした。条件を緩めて再実行してください。"]}


def run(use_fix):
    msgs = diagnose(use_fix)
    if msgs:
        st.session_state.result = {"errors": msgs}
        return
    with st.spinner("計算中…"):
        st.session_state.result = solve_shift(use_fix)


# =========================================================
# 実行ボタン
# =========================================================
b1, b2 = st.columns(2)
if b1.button("① 自動作成", type="primary", use_container_width=True):
    run(False)
if b2.button("② 固定して再計算", use_container_width=True):
    run(True)


# =========================================================
# 結果表示（session_state に保持）
# =========================================================
def show_result(res):
    if not res:
        return
    if res.get("errors"):
        st.error("❌ シフトを作成できません")
        for m in res["errors"]:
            st.write(m)
        return

    sch = res["schedule"]
    st.success(f"{res['label']}（{'固定あり' if res['fixed'] else '自動作成'}）")

    totals = sch.sum(axis=1).rename("勤務時間")
    st.subheader("勤務時間")
    st.dataframe(totals, use_container_width=True)
    st.caption(f"最大 {totals.max()}時間 / 最小 {totals.min()}時間 / 差 {totals.max() - totals.min()}時間")

    st.subheader("シフト表")
    styled = (
        sch.style.map(
            lambda v: "background-color: #F6A068" if v == 1 else "background-color: #FFEEDB"
        )
        .format(lambda v: "")
        .set_properties(**{"text-align": "center", "border": "1px solid #999"})
    )
    st.dataframe(styled, use_container_width=True)
    st.caption("※入力を変更した場合は、再度ボタンを押して作り直してください。")


show_result(st.session_state.result)
