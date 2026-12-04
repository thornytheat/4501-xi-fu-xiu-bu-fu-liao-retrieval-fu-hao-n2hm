> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 戏服修补辅料检索

剧场服装修复师处理戏服辅料修补领料单，从本地业务登记册得到符合针法与入库规格的可领辅料批。按工坊与制作工法选俗名，保留改写前字位；同轴入库批按色差和应领长度排序。修补单每段按原长从一卷裁下，不能拿零头拼成一段；拼配优先少开布卷，使几处补丁看着同色，同等条件下先耗尽残卷。布卷账更新或巡测补录后重新排位，首选拼配未变时沿用旧取料签，变了才作废。

## 本地操作

Python 3.11 标准库即可运行。命令输出 JSON。首次使用可以先跑包含一次状态变更的完整流程。

```sh
export PYTHONPATH=src
python3 -m wardrobetrim demo --dirty
python3 -m unittest discover -s tests -v
```

`demo` 使用独立临时库。`--dirty` 接收无效条目、发布有效增量并重新读库，返回两次查询、变更单和旧回执结果。日常使用可保留状态并逐条提交。

```sh
python3 -m wardrobetrim seed
python3 -m wardrobetrim find-trim --file sample_data/request.json --use-sample-reader
python3 -m wardrobetrim editions
```

## HTTP 服务

```sh
docker compose up --build -d
curl -fsS http://127.0.0.1:18200/healthz
curl -fsS http://127.0.0.1:18200/routes
docker compose exec -T app python3 -m wardrobetrim demo --dirty
docker compose exec -T app python3 -m unittest discover -s tests -v
docker compose down
```

`POST /api/find-trim` 接收与 CLI 相同的查询 JSON。`/api/receipt/{id}` 回读证据。Compose 的 `register` 卷保留登记册与回执。变更动作、输入约束和访问凭据说明见 [接口与运行数据](docs/SPEC.md)。
