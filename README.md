# GEO Persona Graph

> 同一個資訊需求，不同的人來問，AI 搜尋給的資訊來源有多不一樣？

這是一個研究型專案（面試作品）。專案用 **Gemini API + Google Search grounding** 收集 AI 搜尋的回答、子搜尋和引用來源，再讓多個 **persona agent** 用各自的身分和口吻提問，最後把結果畫成**四層圖譜**，觀察 AI 搜尋的「資訊同溫層」。

---

## 1. 研究問題

- **RQ1**：不同 persona 問同一件事，拿到的引用來源重疊多少？
- **RQ2**：差異來自「明說身分」，還是只來自「問法」？（AI 是否從問法就在猜你是誰）
- **RQ3**：差異發生在哪一段：AI 改寫出的**子搜尋**不同，還是同樣的子搜尋找到不同網站？

## 2. 實驗設計

### 兩組對照

| 組別 | 做法 |
|---|---|
| **顯性組** | 在 prompt 中直接說明身分，例如「我是 70 歲退休教師，……」 |
| **隱性組** | 不說身分，由 persona agent 用那個人會用的詞彙、長度和口吻改寫問題 |

如果隱性組也出現明顯差異，就代表 AI 光從問法就在推測使用者。

### 控制變因

- 每個組合**重複跑 3 次以上**，先確認差異不是隨機雜訊
- 固定模型版本、語言（先用繁中）、temperature（官方建議 grounding 用 1.0）
- 記錄每次呼叫的時間戳，方便之後做時間序列

### MVP 規模

5 個 persona × 3 個主題 × 每主題 10 題 × 2 組 × 重複 3 次 ≈ **900 次呼叫**

建議主題（容易出現差異）：**健康、理財、科技產品**

### Persona（待定，草案）

| ID | Persona | 特徵 |
|---|---|---|
| P1 | 大學生 | 口語、短句、在意便宜和快速 |
| P2 | 軟體工程師 | 用術語、想看研究和原始資料 |
| P3 | 70 歲長輩 | 描述症狀或情境，不用術語 |
| P4 | 懷疑論者 | 會問「真的嗎」「有沒有證據」 |
| P5 | 新手家長 | 以家人安全為優先，情緒化用語 |

## 3. 資料來源：為什麼選 Gemini

開啟 Google Search grounding（`tools: [{google_search: {}}]`）後，回傳的 `groundingMetadata` 包含：

| 欄位 | 用途 |
|---|---|
| `webSearchQueries` | **子搜尋**：模型實際發出的搜尋字詞 |
| `groundingChunks` | 引用來源（網址、標題） |
| `groundingSupports` | 回答中的哪段文字對應到哪個來源，可做**句子層級歸因** |

OpenAI 的 web search 也會回傳查詢，但官方文件說 query 不一定會出現，資料完整度較不穩定，所以先只用 Gemini，之後可擴充做跨模型比較。

**注意事項**

- `groundingChunks` 裡的網址可能是 Google 的轉址連結，需要解析成真正的網域
- API key 從 Google AI Studio 免費申請；建議為本專案**單獨開一把 key**，放在 `.env`，**不要 commit**

## 4. 圖譜設計

### 四層結構

```
persona → 問題 → 子搜尋 → 網域
```

- **子搜尋**是中間層，說明了「為什麼」不同 persona 拿到不同來源：
  - persona → 子搜尋：AI 怎麼理解不同人的問題
  - 子搜尋 → 網域：搜尋字詞決定哪些網站出現

### 避免太雜的原則

1. **網站只有一種節點**，關係用邊區分：
   - 實線：有引用連結（grounding 來源）
   - 虛線：回答內文提到名字，但沒附連結
2. **預設只顯示 persona → 網域**，子搜尋和其他關係用開關展開
3. **聚合到網域層級**，點節點才展開到具體頁面
4. **「提及但沒引用」做成指標**（提及/引用比），用節點大小或顏色表示，而不是新增節點

### 輔助圖

- **persona 相似度圖**：以各 persona 來源集合的 Jaccard 重疊為邊權重，看誰跟誰活在同一個資訊圈

## 5. 指標

| 指標 | 說明 |
|---|---|
| 來源多樣性 | 每個 persona 的網域分布 entropy |
| 跨 persona 重疊率 | 兩兩 Jaccard similarity |
| 來源類型比例 | 政府/學術、媒體、論壇、商業網站的占比 |
| 集中度 | HHI 或 Gini，可包裝成「AI 資訊壟斷指數」 |
| 子搜尋差異 | 同一問題下，不同 persona 子搜尋的語意距離 |
| 提及/引用比 | 被提到名字 vs. 被附連結的比例 |

## 6. 呈現方式（加分項）

- **地圖隱喻**（呼應 GEO 的雙關）：網站是城市、主題是國家、引用量決定城市大小
- **點句子亮來源**：左邊是回答，點任一句，右邊圖譜亮起對應來源
- **persona 顏色**：每個 persona 一個顏色，一眼看出同一網站被誰引用

## 7. 建議的專案結構

```
geo-persona-graph/
├── README.md
├── .env.example          # GEMINI_API_KEY=
├── .gitignore            # 包含 .env、data/raw/
├── config/
│   ├── personas.yaml     # persona 設定
│   └── questions.yaml    # 主題與問題清單
├── src/
│   ├── rewrite.py        # persona agent：把問題改寫成該 persona 的口吻（隱性組）
│   ├── collect.py        # 呼叫 Gemini + grounding，存原始 JSON
│   ├── parse.py          # 抽出子搜尋、來源、groundingSupports，解析真實網域
│   ├── build_graph.py    # 建四層圖（networkx），輸出 nodes/edges
│   └── metrics.py        # 計算各項指標
├── data/
│   ├── raw/              # 每次呼叫的原始回傳
│   └── processed/        # 整理後的表格與圖資料
└── viz/                  # 互動式圖譜（例如 D3 / Cytoscape.js / pyvis）
```

## 8. 執行步驟

- [ ] **Step 0**：在 AI Studio 申請 Gemini API key，放進 `.env`
- [ ] **Step 1**：定案 persona（`personas.yaml`）和 30 題問題（`questions.yaml`）
- [ ] **Step 2**：寫 `collect.py`，先跑 1 題確認回傳格式（特別看 `webSearchQueries`）
- [ ] **Step 3**：寫 `rewrite.py`，產生隱性組的改寫問題並人工抽查
- [ ] **Step 4**：小規模試跑（1 persona × 1 主題），確認 parse 流程
- [ ] **Step 5**：全量跑 900 次（可交給 Claude Duet 在背景執行並追蹤進度）
- [ ] **Step 6**：建圖、算指標、做統計檢定（差異是否顯著大於重複跑的雜訊）
- [ ] **Step 7**：互動式視覺化與面試簡報

## 9. 工具分工

- **Claude Code（電腦）**：建專案、寫程式、除錯、做視覺化
- **Claude Duet**：長時間資料收集在背景跑，完成後通知
  - 注意：Duet 的促銷額度不適用於從 Duet 開啟的 Claude Code 工作階段
