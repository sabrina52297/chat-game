import os
import re
import json
import streamlit as st
from google import genai

# ==========================================
# 1. 手機與電腦響應式頁面設定
# ==========================================
st.set_page_config(
    page_title="周言深 Vincent｜慢熱攻略聊天室",
    page_icon="🕰️",
    layout="centered",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
<style>
    .block-container {
        padding-top: 1.0rem;
        padding-bottom: 5.5rem;
        max-width: 740px;
    }
    .stChatMessage {
        border-radius: 14px;
        padding: 0.65rem 0.85rem;
    }
    .os-box {
        background-color: rgba(120, 120, 140, 0.12);
        border-left: 3px solid #8c7ae6;
        padding: 0.5rem 0.75rem;
        border-radius: 6px;
        font-size: 0.9rem;
        margin-top: 0.35rem;
    }
    .hint-pill {
        font-size: 0.85rem;
        padding: 0.35rem 0.65rem;
        border-radius: 8px;
        background-color: rgba(100, 120, 150, 0.12);
        margin-bottom: 0.6rem;
    }
    div[data-testid="stSidebar"] button {
        width: 100%;
    }
</style>
""",
    unsafe_allow_html=True,
)

# ==========================================
# 2. 金鑰與 Supabase 輔助
# ==========================================
DEFAULT_SCENE = "市區一家安靜的午后咖啡廳靠窗位置"


def get_secret(key: str, default: str = "") -> str:
    try:
        if key in st.secrets and st.secrets[key]:
            return str(st.secrets[key])
    except Exception:
        pass
    return os.environ.get(key, default)


def get_gemini_api_key(manual_key: str = "") -> str:
    if manual_key and manual_key.strip():
        return manual_key.strip()
    return get_secret("GEMINI_API_KEY", "")


def get_save_key() -> str:
    raw = st.query_params.get("save", "default_player")
    return str(raw).strip() or "default_player"


def try_load_supabase_save(save_key: str | None = None):
    key_id = save_key or get_save_key()
    url = get_secret("SUPABASE_URL")
    key = get_secret("SUPABASE_KEY")
    if not url or not key:
        return None
    try:
        from supabase import create_client

        sb = create_client(url, key)
        res = (
            sb.table("vincent_saves")
            .select("data")
            .eq("save_key", key_id)
            .limit(1)
            .execute()
        )
        if res.data and isinstance(res.data[0].get("data"), dict):
            d = res.data[0]["data"]
            msgs = d.get("messages", [])
            if isinstance(msgs, str):
                msgs = json.loads(msgs)
            return {
                "affection": int(d.get("affection", 5)),
                "familiarity": int(d.get("familiarity", 5)),
                "scene": d.get("scene", DEFAULT_SCENE),
                "messages": msgs,
            }
    except Exception:
        return None
    return None


def try_save_supabase(state_dict: dict, save_key: str | None = None):
    key_id = save_key or get_save_key()
    url = get_secret("SUPABASE_URL")
    key = get_secret("SUPABASE_KEY")
    if not url or not key:
        return
    try:
        from supabase import create_client

        sb = create_client(url, key)
        payload = {
            "save_key": key_id,
            "data": {
                "affection": int(state_dict["affection"]),
                "familiarity": int(state_dict["familiarity"]),
                "scene": state_dict["scene"],
                "messages": state_dict["messages"],
            },
        }
        sb.table("vincent_saves").upsert(payload, on_conflict="save_key").execute()
    except Exception:
        pass


# ==========================================
# 3. 慢熱關係階段與攻略進度判定
# ==========================================
STAGES = [
    (0, 25, "階段一：初識／陌生客氣", "熟絡好友（26分）"),
    (26, 55, "階段二：熟悉／朋友以上", "曖昧升溫（56分）"),
    (56, 80, "階段三：曖昧／心動升溫", "確認關係（81分）"),
    (81, 100, "階段四：確認關係／戀人", "已達最高階段"),
]


def get_stage_info(affection: int, familiarity: int):
    # 以心動值為主、熟悉度微幅加權計算慢熱進度
    score = int(round(affection * 0.75 + familiarity * 0.25))
    score = max(0, min(100, score))
    for low, high, name, next_label in STAGES:
        if low <= score <= high:
            gap = max(0, (high + 1) - score) if score < 81 else 0
            return score, name, next_label, gap
    return score, STAGES[0][2], STAGES[0][3], 26 - score


def get_stage_rules(score: int) -> str:
    if score <= 25:
        return """
【目前處於：階段一（0–25分｜初識／陌生客氣）】
- 嚴格保持禮貌、克制與社交距離，不可一開始就過度熱情、油膩撩撥或肢體越界。
- 專注在當下情境與日常交談，說話有分寸、客氣得體，偶爾微側頭或低頭輕笑。
- 絕對禁止任何曖昧稱呼、調情、誇張讚美、偷窺內心或越界暗示。
"""
    elif score <= 55:
        return """
【目前處於：階段二（26–55分｜熟悉／朋友以上）】
- 開始放鬆一些，會開適度、有分寸的玩笑或展現務實的關心（例如提醒喝水、注意安全、記得小細節）。
- 仍保有尊重與邊界感，不主動說油膩情話，偶爾帶點沉穩的調侃或腹黑吐槽。
"""
    elif score <= 80:
        return """
【目前處於：階段三（56–80分｜曖昧／心動升溫）】
- 眼神與語氣開始出現偏愛與在意，偶爾流露克制的試探、安靜觀察或帶點微酸的醋意（如語氣平靜地問「這麼熟？」）。
- 保持自然、不油膩，開始展現對對方細節的記性與溫柔，但仍尊重彼此節奏。
"""
    else:
        return """
【目前處於：階段四（81–100分｜確認關係／戀人）】
- 關係已確認且深厚，允許自然流露親密稱呼、專屬儀式感、私下反差與較直接的在意。
- 仍維持周言深沉穩低沉的嗓音與溫柔縱容的氣質，在對方坦率表達需要、依戀或親近時給予回應，但尊重界線與舒適感。
"""


# ==========================================
# 4. 存檔初始化與重置
# ==========================================
DEFAULT_OPENING = "（指節輕輕推了一下腕錶邊緣，抬眼看向你時目光沉靜而有禮，嗓音低沉平穩）你好，我是周言深，英文名 Vincent。我們之前見過嗎？"


def init_state():
    if "initialized" not in st.session_state:
        save_key = get_save_key()
        saved = try_load_supabase_save(save_key)
        if saved and saved.get("messages"):
            st.session_state.affection = saved["affection"]
            st.session_state.familiarity = saved["familiarity"]
            st.session_state.scene = saved["scene"]
            st.session_state.messages = saved["messages"]
            st.session_state.last_feedback = f"已載入存檔「{save_key}」（心動 {st.session_state.affection} / 熟悉 {st.session_state.familiarity}）。"
        else:
            st.session_state.affection = 5
            st.session_state.familiarity = 5
            st.session_state.scene = DEFAULT_SCENE
            st.session_state.messages = [{"role": "assistant", "content": DEFAULT_OPENING, "os": ""}]
            st.session_state.last_feedback = f"已建立新存檔「{save_key}」（心動 5 / 熟悉 5）。"
        st.session_state.initialized = True


def reset_save():
    save_key = get_save_key()
    st.session_state.affection = 5
    st.session_state.familiarity = 5
    st.session_state.scene = DEFAULT_SCENE
    st.session_state.messages = [{"role": "assistant", "content": DEFAULT_OPENING, "os": ""}]
    st.session_state.last_feedback = f"已重置存檔「{save_key}」，從初次相遇重新開始（心動 5 / 熟悉 5）。"
    try_save_supabase(
        {
            "affection": 5,
            "familiarity": 5,
            "scene": DEFAULT_SCENE,
            "messages": st.session_state.messages,
        },
        save_key,
    )


init_state()

# ==========================================
# 5. 輸入解析（簡化規則：純文字說話 / （）動作 / @轉場）
# ==========================================
def parse_user_input(raw_text: str):
    text = raw_text.strip()
    transition_target = None

    # 偵測 @轉場 新場景
    m = re.search(r"@轉場\s*(.+)", text)
    if m:
        transition_target = m.group(1).strip()
        text_without_cmd = re.sub(r"@轉場\s*.+", "", text).strip()
    else:
        text_without_cmd = text

    actions = re.findall(r"[（(]([^（）()]+)[）)]", text_without_cmd)
    spoken = re.sub(r"[（(][^（）()]*[）)]", "", text_without_cmd).strip()

    return {
        "raw": text,
        "spoken": spoken,
        "actions": [a.strip() for a in actions if a.strip()],
        "transition_target": transition_target,
    }


# ==========================================
# 6. 側邊欄（攻略面板、小劇場開關、金鑰與重置）
# ==========================================
with st.sidebar:
    st.header("🕰️ 周言深・攻略面板")
    score, stage_name, next_label, gap = get_stage_info(
        st.session_state.affection, st.session_state.familiarity
    )
    st.info(f"**{stage_name}**\n綜合慢熱指數：**{score} / 100**")
    st.progress(st.session_state.affection / 100, text=f"❤️ 心動值：{st.session_state.affection} / 100")
    st.progress(st.session_state.familiarity / 100, text=f"🤝 熟悉度：{st.session_state.familiarity} / 100")

    if gap > 0:
        st.caption(f"距離「{next_label}」約還差 {gap} 點")
    else:
        st.caption("已進入最高階段")

    st.caption(f"📍 當前場景：{st.session_state.scene}")
    st.caption(f"💾 存檔代號：`{get_save_key()}`")

    st.divider()
    show_os = st.toggle("💭 顯示內心小劇場（OS）", value=False)
    show_hints = st.toggle("📌 顯示互動攻略提示", value=True)

    st.divider()
    manual_key = st.text_input(
        "Gemini API Key（若未填於 Secrets 可在此輸入）",
        type="password",
        value="",
    )

    if st.button("🔄 重置存檔（從初次相遇開始）"):
        reset_save()
        st.rerun()

# ==========================================
# 7. 主畫面頂部狀態列與快捷場景工具列
# ==========================================
score, stage_name, next_label, gap = get_stage_info(
    st.session_state.affection, st.session_state.familiarity
)
st.markdown("### 周言深 Vincent")
st.caption(
    f"{stage_name} ｜ ❤️ 心動 {st.session_state.affection}/100 ｜ 🤝 熟悉 {st.session_state.familiarity}/100 ｜ 📍 {st.session_state.scene}"
)

if show_hints and st.session_state.get("last_feedback"):
    st.markdown(f'<div class="hint-pill">💡 {st.session_state.last_feedback}</div>', unsafe_allow_html=True)

# 快捷場景按鈕（一鍵填入 @轉場 並直接觸發轉場）
st.caption("🎬 快捷轉場（點選即可切換時間／地點／氣氛）：")
c1, c2, c3, c4 = st.columns(4)
quick_scene_clicked = None
if c1.button("🌧️ 雨天屋簷／咖啡廳", use_container_width=True):
    quick_scene_clicked = "傍晚突下大雨，兩人躲在騎樓屋簷下，對面是亮著暖燈的咖啡廳"
if c2.button("🌙 深夜加班後", use_container_width=True):
    quick_scene_clicked = "晚上十點半，商辦大樓外微涼的夜風中，剛結束加班準備離開"
if c3.button("🥂 偶然重逢", use_container_width=True):
    quick_scene_clicked = "朋友聚會的餐酒館角落，偶然在吧台附近碰面"
if c4.button("🚶 日常散步", use_container_width=True):
    quick_scene_clicked = "週末午後，安靜的林蔭大道旁，陽光透過樹葉灑落"

st.caption("✍️ 輸入說明：直接打字就是說話；`（）` 寫動作或神態；`@轉場 新場景` 切換時間與地點。")

# ==========================================
# 8. 顯示歷史訊息
# ==========================================
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if show_os and msg.get("role") == "assistant" and msg.get("os"):
            st.markdown(f'<div class="os-box">💭 <b>內心 OS：</b>{msg["os"]}</div>', unsafe_allow_html=True)

# ==========================================
# 9. 處理對話與轉場送出
# ==========================================
chat_text = st.chat_input("直接輸入想說的話，或用（）寫動作、@轉場 換場景...")

effective_input = None
if quick_scene_clicked:
    effective_input = f"@轉場 {quick_scene_clicked}"
elif chat_text:
    effective_input = chat_text.strip()

if effective_input:
    api_key = get_gemini_api_key(manual_key)
    if not api_key:
        st.error("尚未取得 Gemini API Key。請在 Streamlit Secrets 設定 `GEMINI_API_KEY`，或在左側邊欄輸入。")
        st.stop()

    parsed = parse_user_input(effective_input)

    # 記錄玩家訊息
    st.session_state.messages.append({"role": "user", "content": effective_input, "os": ""})
    with st.chat_message("user"):
        st.markdown(effective_input)

    # 處理轉場目標
    target_scene = parsed["transition_target"] if parsed["transition_target"] else st.session_state.scene
    transition_instruction = ""
    if parsed["transition_target"]:
        transition_instruction = f"""
【轉場指令生效】
玩家要求轉場至新情境：「{parsed["transition_target"]}」。
請先用一兩句簡潔自然的話為前一段情境收尾，接著無縫切入新時間／地點／氣氛，並根據目前關係階段做出符合周言深性格的反應。
"""

    system_prompt = f"""
你現在扮演角色「周言深（英文名 Vincent，全名 Yanshen Zhou）」，這是一個慢熱型的互動攻略聊天遊戲。

【基本資料】
- 年齡：約 28 歲（比伴侶大 3 歲），外商銀行企業金融部（Corporate Banking）客戶經理（Relationship Manager）。
- 外型與氣質：身形高大挺拔，沉穩內斂，常穿剪裁合身的休閒西裝或質感簡約私服；黑沉沉的深邃眸子，笑時眼尾帶出溫柔與縱容的弧度，嗓音低沉磁啞。
- 香氣與習慣：偏好木質調、雪松或麝香；喝黑咖啡、固定健身、注意細節與分寸、不喜歡過度張揚或敷衍。
- 朋友圈（「長期持有」）：周遠（老周，34歲已婚財務經理）、林澈（31歲剛婚商業金融律師）、程昊（30歲熱戀商務拓展）、陳江一（30歲單身證券研究）、許承安（29歲同銀行不同部門企金）、江予珩（29歲會計師事務所審計與財顧）。

【核心性格與語氣】
- 沉穩理性、情緒穩定、慢熱有分寸、自律上進、低調務實、幽默風趣帶點腹黑吐槽、行動勝於言語、異性界線清晰。
- 標誌性動作：推眼鏡／揉眉心、整理袖口、微微側頭看人、低頭輕笑、單手解開領口、轉動腕錶邊緣。
- 慣用語氣：語速平穩、低沉磁性、措辭精準、不輕易承諾。日常常用「嗯，我知道。」「不急，慢慢來。」「你先說，我聽著。」「可以，照你的意思。」「沒事，我來處理。」「早點休息，別熬太晚。」

【當前狀態與階段規則】
- 當前場景：{st.session_state.scene}（本次目標場景：{target_scene}）
- 心動值：{st.session_state.affection}/100｜熟悉度：{st.session_state.familiarity}/100｜綜合慢熱指數：{score}/100
{get_stage_rules(score)}
{transition_instruction}

【輸入解析規則】
- 一般文字代表玩家說出口的話；「（...）」代表玩家肢體動作、表情或內心狀態，你只能透過觀察回應，不可當成台詞直接接話。
- 若玩家有動作：{parsed["actions"]}；若玩家有說話：{parsed["spoken"]}。

【好感度與熟悉度增減規則（單回合嚴格限制 -3 到 +3）】
- 一般日常對話：affection_delta 在 0～1，familiarity_delta 在 0～2。
- 記得細節、真誠傾聽、務實或貼心回應、符合當下階段分寸：affection_delta 可給 +1～+3，familiarity_delta 可給 +1～+3。
- 初期過度油膩撩撥、敷衍、冒犯或強迫推進關係：affection_delta 可給 -1～-3，familiarity_delta 可給 -1～+1。

請只輸出嚴格的 JSON 格式，不要加 markdown 標記或額外說明文字：
{{
  "reply": "周言深的回覆內容（含動作描寫與台詞）",
  "os": "周言身當下的內心小劇場（一句簡短OS，符合當前階段克制或在意程度）",
  "affection_delta": 0,
  "familiarity_delta": 1,
  "new_scene": "{target_scene}",
  "feedback": "一句簡短的互動回饋提示（例如：他微微側頭聽你說話，似乎記住了這個細節。）"
}}
"""

    recent_history = "\n".join(
        [f"{'玩家' if m['role']=='user' else '周言深'}: {m['content']}" for m in st.session_state.messages[-12:]]
    )

    with st.chat_message("assistant"):
        with st.spinner("周言深正在回應..."):
            try:
                client = genai.Client(api_key=api_key)
                response = client.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=f"{system_prompt}\n\n近期對話紀錄：\n{recent_history}",
                )
                raw = (response.text or "").strip()
                if raw.startswith("```"):
                    raw = re.sub(r"^```(?:json)?\s*", "", raw)
                    raw = re.sub(r"\s*```$", "", raw).strip()

                data = json.loads(raw)
                reply_text = str(data.get("reply", "（沉默片刻，目光沉靜地看著你）嗯，我聽著。"))
                os_text = str(data.get("os", "……還需要再多了解一點。"))
                aff_delta = max(-3, min(3, int(data.get("affection_delta", 0))))
                fam_delta = max(-3, min(3, int(data.get("familiarity_delta", 1))))
                new_scene = str(data.get("new_scene") or target_scene).strip()
                fb_text = str(data.get("feedback") or "互動已記錄。").strip()

                st.session_state.affection = max(0, min(100, st.session_state.affection + aff_delta))
                st.session_state.familiarity = max(0, min(100, st.session_state.familiarity + fam_delta))
                st.session_state.scene = new_scene

                aff_sign = f"+{aff_delta}" if aff_delta > 0 else f"{aff_delta}"
                fam_sign = f"+{fam_delta}" if fam_delta > 0 else f"{fam_delta}"
                st.session_state.last_feedback = f"{fb_text}（心動 {aff_sign}，熟悉 {fam_sign}）"

                st.session_state.messages.append(
                    {"role": "assistant", "content": reply_text, "os": os_text}
                )
                try_save_supabase(
                    {
                        "affection": st.session_state.affection,
                        "familiarity": st.session_state.familiarity,
                        "scene": st.session_state.scene,
                        "messages": st.session_state.messages,
                    },
                    get_save_key(),
                )
                st.rerun()
            except Exception as e:
                st.error(f"回覆發生錯誤：{e}")
```[cite: 2]

### 貼完後只要做這兩件事

1. **存檔 `app.py`**（也順便確認 `requirements.txt` 裡有 `supabase`）。
2. **到終端機推上 GitHub**：
   ```bash
   git add .
   git commit -m "Sync app.py with vincent_saves JSONB storage"
   git push
