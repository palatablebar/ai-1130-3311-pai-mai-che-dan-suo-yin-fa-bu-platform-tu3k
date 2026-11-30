> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 拍卖撤单索引发布台

拍卖行索引值班员用它处理撤拍和改版的拍品目录流，取得可回滚的目录索引代际切换指令。处理迟到撤拍、披露级别和双版本索引差异，校验覆盖损失和回退可用性后签发切换指令。

## 启动与演示

```bash
docker compose up -d --build --wait
docker compose exec -T app python -m rebuild_console.cli switch-lot-index --summary
docker compose exec -T app python -m rebuild_console.cli switch-lot-index --case exception --summary
docker compose exec -T app python -m rebuild_console.cli inspect auction_ingress
docker compose exec -T app pytest -q
```

- 接口文档 `http://127.0.0.1:18270/docs`
- 工作台 `http://127.0.0.1:18270/`

调用 `/api/scenarios/regular` 或 `/api/scenarios/exception` 取业务单据，将其中的 `values` 原样 POST 到 `/api/run`。单独执行阶段时，可在接口文档里查看阶段契约。

## 在线执行与回退

签发后的切换单交给在线别名执行（状态存于服务进程，演示可用 `reset` 还原）：

- `POST /api/switchboard/execute`：执行切换单，候选代际上线并保留撤拍标记
- `POST /api/switchboard/withdraw`：晚到的撤拍事件生效，该拍品立即查不到
- `POST /api/switchboard/correct`：受保护拍品公告更正复核，候选漏检仍可售拍品则原切换单失效并回退
- `POST /api/switchboard/rollback`：手动回退到旧代际，已撤拍品不会重新出现
- `GET /api/switchboard/lookup?term=…`：在线检索当前生效代际
- `GET /api/switchboard`、`POST /api/switchboard/reset`：查看或重置在线状态

CLI 的 `--input` 支持 JSON 文件与标准输入 `-`。`--stop-at` 可以在任一阶段停算。可将完整输出保存到文件，再执行 `verify <决策单路径> --input <原单据路径>` 核对。

[业务规格](docs/SPEC.md)
