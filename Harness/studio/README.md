# PrintLab 网页工作台

React + Vite，读取本机 FastAPI 数据。生产启动使用仓库根目录 `scripts/start.sh`。

```bash
npm ci
npm run build
npm run dev
```

开发服务器将 `/api` 转发到本机 8018。工作台可直接新建项目，也可以复制需求到对话。设计配色页面与 Agent 共用项目记录。待打印页面单独提供绑定具体任务的确认流程。
