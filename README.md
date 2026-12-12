# Leaf Dashboard 数据源

BOOX Leaf 墨水屏桌面看板的数据聚合仓库。定时抓取天气 / 美股行情 / 新闻 / 历史上的今天，
清洗为简体中文后输出 `dashboard.json`，供设备端 `com.leaf.dashboard` 自动拉取。

## 数据源（全部免费、无需 API key）

| 模块 | 来源 |
|---|---|
| 天气 | Open-Meteo（深圳 / 旧金山 / 伦敦） |
| 美股行情 | 腾讯行情 `qt.gtimg.cn`（纳斯达克综合 + 美股七巨头） |
| 新闻 | IT之家 + 新华网 RSS |
| 历史上的今天 | 百度百科 `eventsOnHistory` |

## 工作流

- 每天 **北京时间 08:00 / 12:00 / 18:00 / 22:00** 自动运行（`.github/workflows/update.yml`）。
- 也支持在 Actions 页面手动触发（workflow_dispatch）。
- 运行 `aggregate.py` 重新生成 `dashboard.json` 并提交回仓库。

## 部署步骤（一次性）

1. 在 GitHub 新建一个**公开**仓库（例如 `leaf-dashboard-data`）。
2. 把本目录内容推到仓库：

   ```bash
   git init
   git add .
   git commit -m "init: leaf dashboard aggregator"
   git branch -M main
   git remote add origin https://github.com/timsJiangs/leaf-dashboard-data.git
   git push -u origin main
   ```

3. 等首次 Actions 运行（或手动触发一次），确认 `dashboard.json` 已提交。

## 设备端拉取地址

> ⚠️ 国内网络：`raw.githubusercontent.com` 与 `cdn.jsdelivr.net` 通常被墙，
> 请使用 **gcore.jsdelivr.net**（jsDelivr 的 Gcore 节点，国内可达）。

数据发布后的稳定 URL（替换成你的用户名/仓库名）：

```
https://gcore.jsdelivr.net/gh/timsJiangs/leaf-dashboard-data@main/dashboard.json
```

在 BOOX 设备上：打开 Leaf Dashboard 的设置 → 填入上面的 URL → 设置刷新间隔即可。
客户端会定时联网拉取并刷新墨水屏（活跃窗口 08:00–22:00）。

> 注：jsDelivr 对 GitHub 分支内容有最长约 12 小时的缓存；工作流在每次更新后
> 会自动调用 purge 接口强制刷新，因此设备通常能及时拿到最新数据。

## 本地运行

```bash
python3 aggregate.py            # 输出到标准输出
python3 aggregate.py dashboard.json   # 写入文件
```

仅依赖 Python 标准库，无需 `pip install`。
