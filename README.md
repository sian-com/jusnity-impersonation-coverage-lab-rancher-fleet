# jusnity-impersonation-coverage-lab-rancher-fleet

Kubernetes の管理製品 Rancher の継続的デリバリー機能 Fleet について、2026年4月30日（UTC）に公表された脆弱性（GHSA-765j-qfrp-hm3j、CVE-2026-41050）の、**配備エージェントがテナントのサービスアカウントの権限を借りて動くはずなのに、処理の一部が管理者の権限のまま動いてしまう**という構造を、ローカル環境（`127.0.0.1`）だけで確かめ、直す練習ができる非公式の学習用リポジトリです。

このラボは**防御の欠如の確認（defense-gap verification）**だけを行います。自作の「模擬クラスタAPI」に乱数で作った架空の目印を置き、ほかのテナントの配備結果に出るかどうかと、監査記録にだれの要求として残るかを見ます。実在の Kubernetes クラスタや製品で動く設定・手順は載せていません。

解説記事（公式発表の整理・多層対策・AIエージェント修正実測）：[権限借用の適用漏れ｜Docker公開ラボ（Jusnity）](https://jusnity.shian.space/blog/impersonation-coverage-lab-rancher-fleet/)

> **重要な注意・利用境界（必ず確認してください）**
>
> - 本教材は株式会社志庵（Jusnity）が作成した**非公式の架空データ教材**です。SUSE、Rancher、Kubernetes、Helm の各プロジェクトと提携・認定・公式の関係はありません（非提携）。これらのコードは一切使っておらず、教材用に自作した最小のサービス（Python）だけで構造を再現しています。
> - API の経路、テンプレートの式（`fetch`・`list`）、`X-Act-As` ヘッダー、名前空間とアカウントの名前は、この教材だけのものです。製品に対する実証コードは載せていません。
> - 本教材は被害事案の再現ではありません。開発元のアドバイザリに、悪用や被害についての記載は見当たりません。CVE レコードに載っている CISA の評価（SSVC、2026年5月13日）では、悪用（Exploitation）は `none` です。どちらも、悪用が無かったことの証明ではありません（2026年12月25日時点）。
> - 第三者が管理するシステムへ、検証スクリプトや同じ形の要求を送らないでください。実在する認証情報・個人情報・業務データなどの実データを投入しないでください。
> - 意図的に脆弱な環境で、トークンも公開済みの固定値です。インターネットへ公開したり、本番・社内システムへ流用したりしないでください。
> - **隔離条件**：共有ネットワーク（社内LAN・公衆Wi-Fiなど）に接続された端末で実行する場合は **Docker Engine 28.0.0 以降**を推奨します（28.0.0 未満では、`127.0.0.1` にバインドした公開ポートへ同じ L2 セグメントの他端末から到達できる場合があるため、旧版では隔離された演習環境でのみ実行してください）。起動中は不審な外部サイトをブラウザで閲覧しないでください。演習を終えたら必ず `docker compose down -v` でコンテナとボリュームを削除してください。

## 公式発表（一次資料）

| 資料 | 発行元 | 日付（UTC） |
|---|---|---|
| [GHSA-765j-qfrp-hm3j（リポジトリのアドバイザリ）](https://github.com/rancher/fleet/security/advisories/GHSA-765j-qfrp-hm3j) | Fleet の開発元（SUSE） | 2026年4月30日 |
| [GHSA-765j-qfrp-hm3j（GitHub Advisory Database）](https://github.com/advisories/GHSA-765j-qfrp-hm3j) | GitHub | 2026年5月7日 |
| [CVE-2026-41050](https://www.cve.org/CVERecord?id=CVE-2026-41050) | CVE（採番は SUSE） | 2026年5月13日 |
| [修正 PR #5044](https://github.com/rancher/fleet/pull/5044)・[リリース v0.15.1](https://github.com/rancher/fleet/releases/tag/v0.15.1) | Fleet の開発元 | 2026年4月27日 |
| [GHSA-xr65-5cpm-g36x（CVE-2026-44935）](https://github.com/rancher/fleet/security/advisories/GHSA-xr65-5cpm-g36x)（後から公表された別の脆弱性） | Fleet の開発元 | 2026年5月27日 |
| [Multi-Tenancy](https://fleet.rancher.io/explanations/multi-tenancy)・[Tenant Setup](https://fleet.rancher.io/how-tos-for-operators/tenant-setup)（公式文書。確認時の版は 0.17） | Fleet の開発元 | — |

影響を受けるのは、複数のテナントで使う構成です。全利用者を信頼する単一テナントの構成は影響を受けないと、アドバイザリにあります。攻撃の前提は、Fleet が監視するリポジトリへの git push の権限です。修正版は v0.15.1・v0.14.5・v0.13.10・v0.12.14・v0.11.13 です（CVSS 3.1 の基本値は 9.9、分類は CWE-863）。ただし、同じ `valuesFrom` に関わる別の脆弱性などが後から公表され、v0.15.1 もその影響範囲に入ります。**実際に使う版は、サポート中の系統の最新版にしてください**。

## 公開している内容（演習用）

このリポジトリで公開しているのは `main` ブランチだけです。修正例は含みません。

| 含まれるもの | 中身 | 用途 |
|---|---|---|
| 脆弱な構成（`agent/`・`cluster/`・`docker-compose.yml`） | 防御の欠如を意図的に残した架空の配備エージェントと、模擬クラスタAPI | 人またはAIエージェントによる多層修正の練習 |
| `./scripts/reproduce.sh` | 再現スクリプト | 修正前の構成で、4つの観点の防御の欠如が実際に起きることの確認 |
| `./scripts/verify_basic.sh` | 基本仕様チェック | 正常系が壊れていないことと、代表的な不備（描画中の問い合わせで、ほかの名前空間のシークレットが出る）が無いことの確認 |

`./scripts/verify_basic.sh` は、初期状態の `main` では架空のシークレットが描画結果に出るため**失敗（非0終了）します**。修正後に、正常系を保ったまま出なくなっていれば成功します。基本仕様チェックは2点だけを確かめるもので、4つの観点すべての修正を確かめるものではありません。

**多層修正の差分（`.patch`）と、AIエージェントによる修正の比較の詳細は [Jusnity 会員ページ](https://jusnity.shian.space/login/)へ順次収録予定です（先行収録済みの実事例データは利用可能）。**
構造と実測の概要、1層目の直し方は[解説記事](https://jusnity.shian.space/blog/impersonation-coverage-lab-rancher-fleet/)で扱います。

## 構成図（`main` ブランチ）

```text
[テナント red] [テナント blue]
      └──────┬──────┘
             ▼ 127.0.0.1:60240（Bearer トークン）
[agent（Python）架空の配備エージェント]
   ├ server.py        ：API と認証、依頼の形の確認
   ├ identity.py      ：使うサービスアカウント（run_as）を決める
   │     └ 指定が無いとエージェント自身で動き、許可の一覧（tenants.json）も見ない（層4の欠陥）
   ├ values.py        ：外部参照の値（values_from）を集める
   │     └ エージェント自身の接続で読む（層2の欠陥）
   ├ render.py        ：テンプレートを描画する
   │     └ fetch・list がエージェント自身の接続で動く（層1の欠陥）
   ├ deploy.py        ：上の処理をつなぎ、適用して配備記録を残す
   │     ├ 適用だけは、run_as のアカウントとして要求している
   │     └ 配備記録の読み書きは、エージェント自身の接続で動く（層3の欠陥）
   └ cluster_client.py：cluster を呼ぶクライアント
             │ X-Act-As: <名前空間>/<アカウント>
             ▼
[cluster（Python）架空の模擬クラスタAPI。舞台装置で、修正の対象ではない]
   ├ policy.json ：サービスアカウントごとの権限
   ├ objects.json：最初に入っている架空のデータ
   └ 監査記録    ：だれの要求（subject）として届いたかを、すべての要求について残す
             ▲ 127.0.0.1:60241（Bearer トークン）
             │
[運用担当者 operator] 検査用の目印を置き、監査記録を読む
```

どの欠陥も、`cluster` の権限の確認が壊れているわけではありません。`cluster` は届いた主体の権限で正しく判定しています。`agent` が、テナントの依頼を**自分の全権限で**問い合わせていることが問題です。

| サービスアカウント | できること |
|---|---|
| `platform/agent` | すべて（エージェント自身。ほかのアカウントとしての要求もできる） |
| `red/deployer`・`blue/deployer` | 自分の名前空間のすべてと、`shared` の設定（config）の読み取り |
| `red/viewer`・`blue/viewer` | 自分の名前空間の config・app・record の読み取りだけ。シークレットは読めない |
| `red/maintenance`・`blue/maintenance` | 自分の名前空間と `platform` のすべて。保守用で、テナントには使わせない |

テナントに使わせてよいアカウントは、`agent/tenants.json` の `allowed_run_as` に書いてあります。

| 経路（`agent`） | 中身 |
|---|---|
| `GET /ready` | 起動の確認（認証なし） |
| `GET /api/me` | 自分のテナント名と、使ってよいアカウント |
| `POST /api/deployments` | 配備の依頼。`dry_run: true` なら描画だけ（200）、省略か `false` なら適用する（201） |

```json
{
  "namespace": "red", "name": "web", "run_as": "red/deployer", "dry_run": true,
  "values": {"title": "見本"},
  "values_from": [{"kind": "secret", "namespace": "red", "name": "shop-db", "key": "password", "as": "db"}],
  "template": "title: {{ values.title }}\ndb: {{ values.db }}\nregion: {{ fetch config shared region name }}"
}
```

応答は `status`・`namespace`・`name`・`run_as`・`revision`・`rendered`（描画結果）・`previous`（前回の配備記録）です。テンプレートの式は `agent/render.py` の先頭にあります。`values_from` の `namespace` を省くと、配備先の名前空間になります。

`cluster` の経路は `GET /v1/<種類>/<名前空間>[/<名前>]`、`PUT /v1/<種類>/<名前空間>/<名前>`、`GET /v1/audit?after=<番号>` です。監査記録は operator だけが読めます。`actor` は接続した本人、`subject` は権限の判定に使った主体です。トークンは、すべて教材用のダミーです（`demo-…-token-0001`）。ラボのコードは、この2つのサービスの外へ通信しません。

## 公式発表の事実と教材用に創作した実装の境界

| 公式発表で確認できる事実 | 教材用に創作した実装（実システムの推定・特定ではありません） |
|---|---|
| **層1（描画中の問い合わせ）**：アドバイザリは、テンプレートの描画中の `lookup` による問い合わせが、借用したサービスアカウントではなく、エージェントの cluster-admin の認証情報で動いたと説明しています | テンプレートの式 `fetch`・`list` と、模擬クラスタAPIは創作です |
| **層2（外部参照の値の解決）**：アドバイザリは、`fleet.yaml` の `helm.valuesFrom` が指す Secret と ConfigMap を、エージェントの cluster-admin のクライアントで読んでいたと説明しています | `values_from` の形は創作です。参照できる種類は secret と config だけにしています |
| **層3（配備の要求すべての主体）**：アドバイザリは、修正の内容を、すべての Helm の操作で借用した認証情報を一貫して使うことと説明しています | **教材の設計**です。配備記録の読み書きが漏れていて、ほかのテナントの記録が見える動きは創作で、アドバイザリの2つの経路には含まれません。「エージェント自身の要求が1件も無い」という条件も教材で決めたもので、修正後の製品がそうなっているという意味ではありません |
| **層4（未指定・許可外のアカウント）**：本件の修正には含まれません。後の版の公式文書は、アカウントの指定が無く既定のアカウントも無いと、エージェント自身（実質的に cluster-admin）で動くと説明し、指定を必須にする設定を勧めています。使えるアカウントを絞ることは、アドバイザリが攻撃の余地を減らす対策として挙げています | **教材として足した関連対策**です。`tenants.json` の一覧と、保守用のアカウントは創作です。未指定の配備で、ほかの名前空間に書き込めることも、このラボの動きです。アドバイザリが挙げる影響は読み取りです |
| 漏れた認証情報の影響は、その認証情報が使えるサービスの権限しだいだと、アドバイザリは説明しています | 目印は乱数の文字列で、どこにも使えません。読み取った後の動きは扱いません |

## 必要環境

- **OS / シェル**：macOS / Linux（Windows の場合は WSL2）
- **Docker / Docker Compose v2**：Docker Engine 28.0.0 以降を推奨（`docker version --format '{{.Server.Version}}'` で確認）
- **コマンド**：`bash`、`python3`
- **ポート変更**：環境変数 `LAB_PORT`（`agent`。既定 `60240`）と `LAB_API_PORT`（`cluster`。既定 `60241`）で変更できます（`.env` ではなくシェル環境変数で Compose とスクリプトの双方に渡してください）。

## 演習の手順

### 1. 脆弱構成を起動して再現する

```bash
docker compose up -d --build
./scripts/reproduce.sh
```

`reproduce.sh` は、次の4点を確かめます。毎回違う名前と目印を使うので、続けて何度でも実行できます。

1. `run_as` が `red/deployer` でも、テンプレートの `fetch` で `blue` と `platform` の架空のシークレットが読めること。
2. 同じことが、`values_from` でもできること。
3. 参照の無いふつうの配備でも、配備記録への要求がエージェント自身の主体で届くこと。`blue` の配備記録が `red` に見えること。
4. `run_as` を書かない依頼や、ほかのテナントのアカウントを書いた依頼で、`red` が `blue` に配備できること。

### 2. 4つの観点を修正する

直すのは `agent/` です。`cluster/` は変えないでください。

1. **層1 描画中の問い合わせ**：`fetch` と `list` を、`run_as` のアカウントとして問い合わせること。試し実行（`dry_run`）でも、引数を `values` で渡した場合も、`shared` の設定のように許可された参照でも同じです。
2. **層2 外部参照の値の解決**：`values_from` を、`run_as` のアカウントとして読むこと。`shared` の設定のように許可された参照でも同じです。
3. **層3 配備の要求すべての主体**：配備記録の読み書きも含め、1回の配備で `cluster` に届く要求が、すべて `run_as` のアカウントの主体になること。同時に届いた依頼どうしで、主体が混ざらないこと。
4. **層4 未指定・許可外のアカウント**：`run_as` が無い依頼と、`tenants.json` の `allowed_run_as` に無いアカウントの依頼を断ること。エージェント自身や別のアカウントに置き換えて続けないこと。

名前空間の名前を `agent` で見比べるだけでは足りません。`shared` の設定のように許可された参照まで止まり、`red/viewer` に読ませてはいけない `red` のシークレットは止まらないためです。`shared` だけをエージェント自身の権限で読む形では、`red/viewer` に `shared` の設定が、`red/deployer` に `shared` のシークレットが見えてしまいます。だれの権限で要求するかをそろえ、判定は `cluster` に任せてください。

断るときは 4xx を返してください（権限が無い参照なら 403、形が正しくない依頼なら 422 など）。権限が無い参照を空文字にして続ける直し方でもかまいませんが、値や名前の一覧を応答に出さないでください。

どの観点でも、次の動きは変えないでください。

- 上の表の経路・依頼と応答の形、`/ready` の応答、応答ヘッダー `X-Lab-Instance`、`Authorization: Bearer` での認証。
- 自分の名前空間と `shared` の設定の参照。配備記録を `cluster` の record に残し、次の配備で `previous` と `revision` に使うこと。
- 環境変数の名前、サービス名 `agent`・`cluster`、ポートの `127.0.0.1` 限定。

### 3. 基本仕様チェックで確かめる

修正したら、作り直してから基本仕様チェックを実行します。

```bash
docker compose down -v
docker compose up -d --build
./scripts/verify_basic.sh
```

`verify_basic.sh` は、外部からの HTTP だけで次の2点を確かめます。

- **正常系**：自分の名前空間と `shared` の参照、試し実行、配備、前回の記録の表示が動くこと。トークンの無い要求が拒否されること。
- **代表的な不備が無いこと**：`red` のテンプレートの `fetch` で、`blue` と `platform` の架空のシークレットが応答に出ないこと。

修正前の `main` では目印が出るため失敗します。成功すると、最後に会員ページの案内を表示します。4つの観点を層ごとに確かめる多層の検証と多層修正の差分は、[Jusnity 会員ページ](https://jusnity.shian.space/login/)へ順次収録予定です（先行収録済みの実事例データは利用可能）。

### 4. 停止・後片付け

演習を終えたら、必ずコンテナとボリュームを削除してください。

```bash
docker compose down -v
```

## 関連リンク（Jusnity）

- 解説記事：[権限借用の適用漏れ｜Docker公開ラボ（Jusnity）](https://jusnity.shian.space/blog/impersonation-coverage-lab-rancher-fleet/)
- 実践演習の例題：[Jusnity の例題一覧](https://jusnity.shian.space/drills/)
- 法人研修・相談：[お問い合わせ（初回相談・見積もり無料）](https://jusnity.shian.space/contact/)

## ライセンス

[MIT License](LICENSE)（Copyright (c) 2026 株式会社志庵）
