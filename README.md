# iShield Key 本機管理 MVP（非官方原型）

這是獨立製作的本機管理介面原型，並非 Swissbit 官方產品，也未獲 Swissbit 背書。
本專案只提供管理台程式碼，不包含 Swissbit iKMcli、iShield Key Manager、minidriver 或其他 Swissbit 二進位檔。

## 啟動

1. 確認 Windows 已安裝 Python 3.10 或更新版本。
2. 雙擊 `啟動管理台.ps1`，或在此資料夾執行 `python server.py`。
3. 開啟 `http://127.0.0.1:8766`。

請從 [Swissbit 官方下載中心](https://www.swissbit.com/en/my-swissbit/download-center) 另行取得 iShield Key Management Kit，並依 Swissbit 授權條款使用。程式會先尋找 `vendor/iKMcli.exe`，再搜尋使用者 Downloads 中的套件資料夾；也可設定 `IKMCLI_PATH` 指向執行檔。Swissbit 軟體不會由本 Git 專案散布。

## MVP 功能

- 以 iKMcli 讀取連接的 smart-card readers 和裝置序號。
- 手動登記資產、指派持有人／部門、更新狀態。
- 同一序號僅允許一筆資產；比對時忽略大小寫、空白、冒號與連字號，重複登記會提示原有紀錄。
- 掃描裝置後可設定密碼輸出間隔（1–255 ms）；套用前會再次確認，管理台不會讀取或保存靜態密碼內容。
- 保存發放、回收、更新與掃描事件。
- 資料保存在本資料夾的 `ishield_inventory.sqlite3`；該資料庫已列入 Git 忽略清單。

## 範圍與限制

- 僅監聽 `127.0.0.1`，供單一管理工作站使用；不要直接改成對外網路服務。
- CLI 掃描使用唯讀命令；密碼輸出間隔是唯一會寫入裝置的設定，且需要在介面再次確認。本 MVP 不會改 PIN、寫入憑證、重設或清除金鑰。
- 尚未具備登入、角色權限、中央同步、備份還原、AD／Entra 或 PKI 整合。
- iKMcli 是 Swissbit 提供的二進位程式，本專案不重新散布。整合、衍生產品與再分發請依 Swissbit 授權條款處理。

## 專案程式碼授權

目前尚未指定本專案程式碼的開源授權。GitHub 公開可供檢視；若要允許其他人複製、修改或再散布，請先選定並加入一種授權條款。

