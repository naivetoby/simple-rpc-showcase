# Simple-RPC Showcase

[Simple-RPC](https://github.com/naivetoby/simple-rpc) 的微服务示例，使用 Java 21、Spring Boot 4.2.0 和 Simple-RPC 3.6.4。HTTP 网关通过 RabbitMQ 4.2.9 向独立的话题服务追加事件，延迟调用使用 4.2.0 版延迟消息插件。通过查询同一个话题的事件列表，可以比较同步、异步和延迟调用的结果，以及按话题分区后的消费顺序。

## 快速开始

在仓库根目录使用 Docker Compose v2 启动三个容器：`gateway`、`topic-service` 和 `rabbitmq`。两种模式只改变应用镜像；网关和话题服务都通过容器网络连接 `rabbitmq:5672`，宿主机只开放网关 `127.0.0.1:8080`。

### JVM（默认）

```sh
docker compose up -d --build --wait
```

### GraalVM Native Image

选择 `native` 镜像目标。Docker 在 Linux 构建阶段使用 GraalVM JDK 25 编译网关和话题服务，再分别运行两个原生程序：

```sh
APP_MODE=native docker compose up -d --build --wait
```

两种模式择一启动。切换模式前执行 `docker compose down -v`，让下一轮测试从空队列开始。

### 验证调用

网关监听 `127.0.0.1:8080`。服务启动后，向新话题同步追加一个事件，再读取已消费的事件列表：

```sh
url="http://127.0.0.1:8080/topics/demo-$(date +%s)/events"
curl -i -X POST "$url?eventId=first"   # HTTP 200
curl -s "$url"                         # ["first"]
```

再提交一个延迟 3 秒的事件。这次网关立即返回 `202`，事件要等服务端消费后才会出现在列表中：

```sh
curl -i -X POST "$url?eventId=later&mode=delay&delayMs=3000"
# 稍后再次查询
curl -s "$url"                         # 消费完成后：["first","later"]
```

运行完整用例见[构建与测试](#构建与测试)。测试结束后，清理容器、网络和数据卷：

```sh
docker compose down -v
```

## 接口与调用模式

- `GET /topics/{topic}/events`：同步查询已消费的事件 ID，空话题返回 `[]`。
- `POST /topics/{topic}/events`：通过查询参数 `eventId` 指定事件，`mode` 选择投递方式。延迟模式下可指定 `delayMs`（默认 `1000`，范围 `1`–`60000` 毫秒）。

| `mode` | 投递方式 | 成功响应 |
| --- | --- | --- |
| `sync`（默认） | 同步追加，等待服务端结果 | `200` |
| `async` | 提交到异步主队列 | `202` |
| `ordered` | 按 `topic` 投递到异步分区队列 | `202` |
| `delay` | 延迟投递到主队列 | `202` |
| `delayedOrdered` | 延迟投递到 `topic` 对应的分区队列 | `202` |

`202` 只表示已提交，不是消费回执。分区顺序指**同一队列的入队顺序**，不保证跨队列的全局顺序，也不保证延迟消息按发送顺序消费。

服务端按 `(topic, eventId)` 去重。例如，使用默认同步模式重复提交 `first` 会得到 `409`，提交空 `eventId` 会得到 `400`。事件列表和去重记录均保存在单实例内存中，重启后清空。

## 项目结构

项目采用 Maven 多模块布局。`gateway` 和 `topic-service` 是独立的 Spring Boot 应用，只共享 `contracts`，不依赖对方的实现。

| 模块 | 职责 | 源码入口 |
| --- | --- | --- |
| `contracts` | 声明 RPC 客户端、方法别名、分区键和请求 DTO | [客户端接口](contracts/src/main/java/showcase/contracts/client/topic) · [TopicEventDTO](contracts/src/main/java/showcase/contracts/entity/topic/TopicEventDTO.java) |
| `gateway` | 接收 HTTP 请求，调用 RPC 接口并转换响应状态 | [TopicController](gateway/src/main/java/showcase/gateway/controller/TopicController.java) · [客户端注册](gateway/src/main/java/showcase/gateway/config/RpcClientConfig.java) |
| `topic-service` | 校验请求、消费事件并提供同步查询 | [TopicServer](topic-service/src/main/java/showcase/topic/server/TopicServer.java) · [去重处理](topic-service/src/main/java/showcase/topic/handler/TopicDuplicateHandler.java) |

## 构建与测试

使用 JDK 21 和 Maven 在本地构建全部模块：

```sh
mvn clean package
```

启动 JVM 或 Native 双端后，使用 Python 3 运行同一套[端到端冒烟测试](scripts/smoke.py)：

```sh
python3 scripts/smoke.py
```

脚本会等待服务就绪，并用独立话题验证五种投递方式、参数校验及重复请求。全部通过时输出：

```text
OK: sync, validation, duplicate, async, partition order, delay and partitioned delay
```

可通过 `SHOWCASE_URL` 指定网关地址。CI 对 JVM 和 Native 双端各测两次，分别使用平台线程和虚拟线程，并在业务方法内核对实际消费线程。Compose 使用 `RPC_VIRTUAL_THREADS=true` 切换话题消费者；非 Web 常驻服务 `topic-service` 已设置 `spring.main.keep-alive=true`。

### RPC 服务端性能对照

性能测试仅手动运行：在 GitHub **Actions → RPC consumer benchmark → Run workflow** 选择 `matrix`（完整 12 组）或 `paired`（Native 10 ms，五轮同机交替对照）。客户端始终是 JVM 虚拟线程，两组只切换服务端消费线程。PR 自动运行冒烟测试，不触发压测。

[统一测试入口](.github/workflows/consumer-benchmark.yml)比较 JVM / Native × 平台线程 / 虚拟线程 × 50 / 20 / 10 ms 阻塞耗时，共 12 组。各组在独立 Linux runner 和真实 RabbitMQ 上运行，同一版本的 GraalVM 25、同样的 JVM 压测客户端直连 RPC，仅改变服务端。服务端固定 10 个同步消费者，队列 TTL 1500 ms、回包超时 3000 ms、最大堆 384 MiB，绑定两个逻辑核。Native 服务端只构建一次。

理论容量按 `10 × 1000 / 处理毫秒数` 估算。前 15 秒按 50% 容量发送，后 90 秒按 200% 发送；分别统计 `[5,14)` 和 `[75,105)` 秒内实际开始的请求，等待回包后按同一批请求计算按时成功 QPS、成功 P99 和超时率。超时包括超时回包及超过预算的成功回包；服务端完成数单列，不等于客户端成功数。

Actions 汇总表同时给出目标与实发 QPS、服务端进程平均 CPU（单核为 100%）及 RSS 中位数。窗口跳过或错误、实发偏离目标超过 1% 时标记该窗口无效；全程跳过另计。原始日志、进程采样和汇总 CSV 随运行归档。这是固定并发、模拟阻塞任务的单轮对照，不用于推算线上容量。
