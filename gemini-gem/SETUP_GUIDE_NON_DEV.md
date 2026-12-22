# 1-Minute Setup Guide for Non-Developers (Gemini Chat / Gem)
# 非技術同事 1 分鐘設定教學（Gemini Chat / Gem）

Most colleagues use **Gemini Web / App** instead of developer tools. Follow these 4 simple steps once to create your own **Staff Duty Swap Assistant** Gem — no coding or installation required.

大部分同事平時只用一般 **Gemini 網頁版或手機 App**，不需要安裝任何開發軟件。只需花 **1 分鐘** 做一次以下 4 個步驟，以後每次換更直接掉最新 Excel 入去就得！

---

## Step 1 — Download Two Knowledge Files / 下載兩個檔案

From this repository's [`gemini-gem/`](./) folder, download:
1. [`duty_swap.py`](./duty_swap.py) — the calculation engine (handles Excel strikethroughs, working hours & 7-day rule automatically)
2. [`SWAP_RULES.md`](./SWAP_RULES.md) — shift swap rules reference

從本頁的 `gemini-gem/` 資料夾下載上述兩個檔案到電腦或手機。

---

## Step 2 — Create Your Gem in Gemini / 在 Gemini 建立專屬 Gem

1. Open [gemini.google.com](https://gemini.google.com) → left sidebar → **Gem manager (Gem 管理員)** → **New Gem (建立新 Gem)**。
2. **Name (名稱)**: `Staff Duty Swap Assistant` (or `換更小幫手`).
3. **Instructions (指令)**: Copy the ENTIRE contents of [`GEM_INSTRUCTIONS.md`](./GEM_INSTRUCTIONS.md) and paste it into the Instructions box.
4. **Knowledge (知識庫)**: Click **Upload files (上傳檔案)** and upload BOTH files from Step 1:
   - `duty_swap.py`
   - `SWAP_RULES.md`
5. Click **Save (儲存)**!

---

## Step 3 — Pick a High-Tier Model / 選用高階模型（重要！）

When starting a chat with your new Gem, select **Gemini Pro / Thinking** (or the highest reasoning model available in your Gemini plan) at the top model selector.

> **Why?** Higher-tier models reliably invoke Python Code Execution on the attached `duty_swap.py` script and handle 2-step chain swaps cleanly without guessing cells or misreading strikethroughs.

每次開新對話用這個 Gem 時，建議在上方模型選單揀 **Gemini Pro / Thinking**（或你帳戶內最高階的推理模型），確保系統準確行 Python 程式計數，唔會睇錯刪除線（strikethrough）或計錯連續返工日數。

---

## Step 4 — How to Use Every Time You Need a Swap / 日常使用流程

1. Open your **Staff Duty Swap Assistant** Gem.
2. Upload your **latest** Leave & Relief Shift Calendar (`.xlsx`) directly in the chat.
3. Say `"Hi"` (or tell it directly: *"I'm Daniel, I want to swap 4/1/2027 so I can take AL"*).
4. Pick your preferred language (**English / 書面中文 / 廣東話口語**), tell it if there are colleagues you prefer to ask first (or avoid), and review the ranked options (**Easiest → Hardest**).
5. Pick an option number → copy the verified **Shift duty swapping** form straight onto the paper form, and copy the polite WhatsApp draft to ask your colleague!

---

## Troubleshooting / 常見問題

- **"Gemini didn't run the script / seemed to guess"** → Check that **Code Execution** is allowed, you selected **Gemini Pro / Thinking**, and `duty_swap.py` is attached in the Gem's Knowledge section. You can reply: `"Please run duty_swap.py in Python on my uploaded Excel file."`
- **"The shift shown doesn't match the latest swap"** → Make sure you uploaded the **most up-to-date** Excel file from the shared drive, and check whether the old name has strikethrough formatting in Excel.
- **"Weekend date shows no options"** → Ask Gemini to widen the search window (e.g., `"Search up to 3–4 months ahead"`).
