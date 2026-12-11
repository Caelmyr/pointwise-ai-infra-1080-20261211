# Sortfolio 退货分拣台

Sortfolio 用复检记录训练判定卡。离线读板把周转单发到库带、隔离道或人工工作台，并保存本班实际分拣回执。项目使用 Python 3.11 标准库和本地 SQLite。

## 本机运行

从本目录执行。样例会使用本地 `var` 目录保存分拣回执。

```sh
export PYTHONPATH=src
python3 -m unittest discover -s tests -v
python3 -m sortfolio demo
python3 -m sortfolio bench --rows 247 --repeat 5
python3 -m sortfolio fuzz --rounds 32
python3 -m sortfolio serve
```

在另一个终端查询服务和可用接口。

```sh
curl -fsS http://127.0.0.1:22230/healthz
curl -fsS http://127.0.0.1:22230/routes
curl -fsS -H 'Content-Type: application/json' --data-binary @examples/training.json http://127.0.0.1:22230/api/fit
```

也可直接走本地 CLI，从已有复检记录和质检单构造班次封卡请求，再扫描实体周转单。

```sh
mkdir -p var
python3 -m sortfolio fit --input examples/training.json > var/model.json
python3 -c 'import json; from pathlib import Path; load=lambda path: json.loads(Path(path).read_text()); print(json.dumps(dict(shift="day-a", mode="qr", model=load("var/model.json"), witnesses=load("examples/witnesses.json"))))' > var/day-a.json
python3 -m sortfolio seal-reviewed --input var/day-a.json
python3 -m sortfolio reader-plan --input examples/ticket.json
python3 -m sortfolio scan --input examples/ticket.json
python3 -m sortfolio read --input examples/ticket.json
```

`--db` 在动作名前传入，可以指定不同的班次台账文件。`bench` 输出文件数、拟合 P95、吞吐和临时内存峰值。`fuzz` 以固定种子模拟复检重发和换片，核对到件指纹及冲突拒收。

## 资料

- [数据和读板协议](docs/SPEC.md)
- [分拣台各层和台账](docs/DESIGN.md)

## 容器运行

```sh
docker compose up --build -d
curl -fsS http://127.0.0.1:22230/healthz
docker compose down
```
