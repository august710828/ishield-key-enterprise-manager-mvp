# iShield Key 本機管理 MVP（非官方原型）

這是獨立製作的本機管理介面原型，並非 Swissbit 官方產品，也未獲 Swissbit 背書。介面支援繁體中文與英文。
原始碼不直接保存 Swissbit 二進位檔。免安裝發佈包包含未修改的 iKMcli、Swissbit LICENSE 與 iKMcli 開源授權聲明；不包含 GUI iShield Key Manager 或 minidriver。散布發佈包須遵守適用的 Swissbit 授權範圍。

## 啟動

1. 確認 Windows 已安裝 Python 3.10 或更新版本。
2. 雙擊 `啟動管理台.ps1`，或在此資料夾執行 `python server.py`。
3. 開啟 `http://127.0.0.1:8766`。

使用原始碼啟動時，請從 [Swissbit 官方下載中心](https://www.swissbit.com/en/my-swissbit/download-center) 取得 iShield Key Management Kit，並依套件授權使用。程式會先尋找隨免安裝包內附的 iKMcli，再搜尋 `vendor/iKMcli.exe` 和使用者 Downloads 中的套件資料夾；也可設定 `IKMCLI_PATH` 指向執行檔。

## 建置免安裝 Windows 發佈包

現成免安裝包：[iShieldKeyManagerPortable-v0.1.0.zip](iShieldKeyManagerPortable-v0.1.0.zip)。解壓後直接執行 EXE；首次啟動會開啟本機管理頁面。

使用 Python 3.15 或受支援的 Python 版本，並先安裝 PyInstaller：

```powershell
python -m pip install PyInstaller
```

確認 Swissbit 套件位於預設 Downloads 路徑後，執行 `build_portable.ps1`。其他位置可先設定 `IKM_KIT_DIR` 為包含 `iKMcli`、`LICENSE` 和 `version.txt` 的套件資料夾。腳本會產生 `portable-release/iShieldKeyManagerPortable-v0.1.0.zip`，其中包含單一免安裝 EXE、原始 iKMcli 及所有授權聲明。若要散布此包，須依 Swissbit 對這份套件的授權範圍處理。

使用者解壓縮後直接執行 `iShieldKeyManagerPortable.exe`；程式會開啟本機管理頁面，不需要安裝 Python。資料庫保存在 EXE 同一資料夾。

## MVP 功能

- 以 iKMcli 讀取連接的 smart-card readers 和裝置序號。
- 管理介面可切換繁體中文／英文，並在本機記住語言選擇。
- 以 iKMcli 自動列出連接中 iShield Key 可探索的 Passkey 服務網域，並在本機建立服務註冊清冊。
- 重新盤點時保留先前紀錄並標示「本次未列出」；這不代表服務端註冊已撤銷。
- 手動登記資產、指派持有人／部門、更新狀態。
- 同一序號僅允許一筆資產；比對時忽略大小寫、空白、冒號與連字號，重複登記會提示原有紀錄。
- 掃描裝置後可設定密碼輸出間隔（1–255 ms）；套用前會再次確認，管理台不會讀取或保存靜態密碼內容。
- 保存發放、回收、更新與掃描事件。
- 資料保存在本資料夾的 `ishield_inventory.sqlite3`；該資料庫已列入 Git 忽略清單。

### Passkey 盤點隱私與限制

- 先按「掃描連接裝置」，只連接要盤點的一把 iShield Key，再輸入該金鑰的 FIDO PIN 並按「自動盤點服務」。
- PIN 只在本機操作期間傳給 iKMcli，不會寫入資料庫、事件或伺服器；目前 iKMcli 要求以命令列參數接收 PIN，因此同一台電腦上具備足夠權限的程式可能在執行期間讀到它。
- 本功能只保存可辨識的服務網域、金鑰序號與掃描時間；不保存 PIN、帳號名稱、credential ID、私鑰或 OTP。
- 只會列出金鑰可探索的 Passkey，不代表使用者所有網站註冊。FIDO/U2F 或非可探索憑證可能無法由金鑰列出；若 iKMcli 輸出格式無法辨識，程式會拒絕保存該次結果。
- 服務清冊僅存於本機 SQLite，沒有中央同步或多使用者權限控管。

## 範圍與限制

- 僅監聽 `127.0.0.1`，供單一管理工作站使用；不要直接改成對外網路服務。
- CLI 掃描使用唯讀命令；密碼輸出間隔是唯一會寫入裝置的設定，且需要在介面再次確認。本 MVP 不會改 PIN、寫入憑證、重設或清除金鑰。
- 尚未具備登入、角色權限、中央同步、備份還原、AD／Entra 或 PKI 整合。
- iKMcli 是 Swissbit 提供的二進位程式，本專案不重新散布。整合、衍生產品與再分發請依 Swissbit 授權條款處理。

## 專案程式碼授權

目前尚未指定本專案程式碼的開源授權。GitHub 公開可供檢視；若要允許其他人複製、修改或再散布，請先選定並加入一種授權條款。
