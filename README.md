# 美股技术面雷达（Pixel 手机 PWA + GitHub 云端自动更新）

每天美股收盘后（周一至周五美东时间 16:30，自动适配夏令时/冬令时），由 GitHub Actions 云端自动扫描 **自选 + QQQ + S&P 500 + IWM（罗素 2000）** 共约 2,350+ 只美股，计算 **周线共振 + 均线/维加斯通道 + MACD 金叉/底背离 + 布林收口/VCP + ATR-ZigZag 波浪浪型**，并自动发布到你的专属手机端 PWA 网页。

---

## 3 分钟上线并安装到 Google Pixel 手机

### 第 1 步：把 `J:\antigravity\screener-app` 上传到 GitHub
1. 登录 [GitHub](https://github.com/new) 新建一个仓库（例如 `us-stock-radar`，**推荐选 Public**，免费版 GitHub Pages 直接可用）。
2. 把 `J:\antigravity\screener-app` 文件夹里的全部内容（包含 `.github`、`scripts`、`docs`、`requirements.txt`、`README.md`）推送到该仓库：
   - 如果用 **GitHub Desktop**：点 *Add Existing Repository* 选择 `J:\antigravity\screener-app` → *Publish repository*。
   - 如果用命令行（安装 Git 后）：
     ```powershell
     cd J:\antigravity\screener-app
     git init -b main
     git add .
     git commit -m "feat: initial US stock screener PWA"
     git remote add origin https://github.com/<你的用户名>/us-stock-radar.git
     git push -u origin main
     ```

### 第 2 步：开启 GitHub Pages 与 Actions 写入权限
1. 进入你的 GitHub 仓库 → **Settings → Pages** → **Build and deployment → Source** 选择 **GitHub Actions**。
2. 进入 **Settings → Actions → General → Workflow permissions** → 勾选 **Read and write permissions** → 点击 **Save**。
3. 进入顶部 **Actions** 标签页 → 选择 **Daily US Stock Screener & Deploy PWA** → 点击 **Run workflow** 手动触发一次首次部署（约 1 分钟完成）。

### 第 3 步：在 Google Pixel 上一键安装成 App
1. 部署完成后，在 **Actions → deploy-pages** 或 **Settings → Pages** 中拿到你的专属网址：
   `https://<你的用户名>.github.io/us-stock-radar/`
2. 在 **Pixel 手机的 Chrome 浏览器** 打开这个网址。
3. 点击页面右上角的 **「安装App」** 按钮（或点 Chrome 右上角菜单 `⋮` → **添加到主屏幕 / 安装应用**）。
4. 桌面即会出现 **「美股雷达」** 图标，点击全屏启动，以后每个交易日收盘后云端自动更新，无需开电脑！

---

## 本地调试（可选）
在电脑上直接启动本地静态服务器即可预览：
```powershell
cd J:\antigravity\screener-app\docs
python -m http.server 8080
```
然后浏览器打开 `http://localhost:8080`。
