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

## 开班封卡

`open-shift` 是开班的正常入口。调用方只给本班编号、训练批拟合模型、独立全项质检单 `quality` 和开班实际待处理票 `pending`，程序自己在 `paper`（只查 `seam` 的旧纸票读板）和 `qr`（全项检查位）之间选一套载体并签封：两套候选卡分别模拟全部待处理票，自动动作数最多的一套胜出，打平时偏向全项 `qr`。选择依据、采用的读板和质检结论随班次落盘，`shift-opening` 可在重启后按班号查回；只读预演用 `plan-opening`，不占用班次。质检失败（缺已确认的 `hold`/`release`、质检车号与待处理名单重复、或去向不吻合）时整个请求被拒绝，不写封卡。

```sh
python3 -m sortfolio open-shift --input opening-request.json
python3 -m sortfolio shift-opening --input <(printf '{"shift":"day-a"}')
```

签封后的班次直接走正常 `scan`、`read`、`receipts` 和 `floor-report`。回执里的 `mode` 是票据载体、`reader_mode` 是实际读板；两者不同的票进 `review-cart` 并带 `carrier-unavailable` 原因，交人工台处理，系统不会替没查的迹象补造读数。旧的 `seal`、`seal-reviewed` 值班入口保留供维护。

## 现场验证

仓库内置一条端到端复验脚本，覆盖整包/不均匀拆片拟合一致性、两载体同到班次的扫描与读回、旧纸票已查无与未检查迹象的去向差异、跨班换卡复查以及质检失败不占班次：

```sh
python3 -I scripts/field_verification.py
```

## 资料

- [数据和读板协议](docs/SPEC.md)
- [分拣台各层和台账](docs/DESIGN.md)

## 容器运行

```sh
docker compose up --build -d
curl -fsS http://127.0.0.1:22230/healthz
docker compose down
```
