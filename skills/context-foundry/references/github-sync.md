# GitHub同期 (v0.2.0)

## 設計と制限

既定は従来のローカルJSON。同期は任意、プロファイル単位の明示的な操作のみ。専用サーバーや外部Pythonパッケージは不要。

各利用者が自身のGitHubアカウントに作成した、Skill本体とは別の独立した非公開リポジトリを利用する。Fork・公開・internalリポジトリは拒否する。共有者やGitHubからデータを隠す仕組みではない。公開設定に変更しないこと。接続時と送信直前に非公開設定を確認するが、後からの公開設定変更を防ぐことはできない。

GitHub側の profiles/<profile-id>.json には全履歴を含む平文JSONを保存する。既存のスキーマv1を維持。暗号化、フィールド単位の選択同期、自動マージ、全履歴の削除は未実装。機密データや削除保証が必要なデータは別のローカル専用プロファイルに置く。1プロファイル750 KiB以下の小規模情報向け。高頻度のデータベース、大きなログ・モデル・バイナリの保管には使わない。

## 初回セットアップ

### 一括セットアップ（推奨）

GitHub CLI（任意）でログイン済みなら、その認証を利用できます。未ログインなら利用者が自身の端末で `gh auth login --hostname github.com` を実行してください。追加権限の付与やログイン操作をAIが勝手に行わないでください。GitHub CLIの認証は広いアクセス権を持つ場合があります。最小権限を優先する場合は下記の手動設定と `--auth env` を利用してください。

Macのターミナル、リポジトリ直下（Windows PowerShellでは python3 を python に変更）:

```sh
python3 skills/context-foundry/scripts/context.py setup --github --auth gh --create --device mac-m1max --label "My Mac"
# 表示されたアカウント・作成予定・端末を確認して同意した場合のみ:
python3 skills/context-foundry/scripts/context.py setup --github --auth gh --create --repo OWNER/context-foundry-data --device mac-m1max --label "My Mac" --apply
```

初回の適用時はプレビューに表示された OWNER/リポジトリ名を --repo で明示してください。アカウント切替による作成先の取り違えを防ぎます。既存の専用非公開リポジトリを再利用するか、なければ認証アカウント直下に context-foundry-data を作成します。作成には対応するGitHub権限が必要です。アクセスできない場合は自動で権限を拡大せず手動設定に切り替えてください。2台目以降は別の端末ID（例: windows-rtx3060）で同じ手順を行い、既存リポジトリを利用します。新しい端末のラベルだけ指定した場合はユニークなIDを生成するので、プレビューで表示されたIDを適用時の --device に指定してください。端末の自動認証・指紋採取はしません。別の端末のプロファイルを取り込む際は github pull を使用します。

初回設定はGit外のローカル settings.json に保存されます。認証トークンは保存しません。以後、通常のCLIの --profile と github の --repo は省略可能です。明示的な --profile は引き続き利用できます。設定済みのリポジトリIDやブランチの変更は拒否します。変更したい場合は別の --store を選択します。setup はデータ送信・取り込み・ハードウェア収集を自動実行しません。

```sh
python3 skills/context-foundry/scripts/context.py github list
python3 skills/context-foundry/scripts/context.py github push
# 全履歴と保存先の確認・同意後のみ:
python3 skills/context-foundry/scripts/context.py github push --apply --confirm-history
```

ローカルだけで使う場合は setup --device my-pc --label "My PC" --apply で既定プロファイルを設定できます。既存データは上書きしません。認証・通信や設定の失敗後は setup を再プレビューし、作成済みリポジトリを確認してください。

### 手動・最小権限のセットアップ

1. GitHubのNew repositoryで、自分が所有する context-foundry-data を **Private** で作成し、READMEを追加して初期化する。SkillのForkやソースリポジトリは使用しない。Actions等は不要。
2. Settings > Developer settings > Personal access tokens > Fine-grained tokensで、このデータリポジトリだけを選び、Contents: Read and write（読み取り専用端末ならRead）を設定する。期限も設定する。
3. 各PCのローカル環境に CF_GITHUB_TOKEN を安全に設定する。AIチャット、コマンド引数、シェル履歴、プロファイル、Gitにトークンを記載しない。OSの秘密情報管理機能等から環境変数に渡す。同期後は環境変数を解除する。
4. 既存Skillを更新する場合、旧Skillのコードのみを別の場所に退避し、READMEの導入手順で最新版を配置する。ローカルデータは変更しない。別PCには異なるプロファイルIDを使用する。ラベルは端末の真正性の証明ではない。

認証を設定したシェルで、リポジトリ直下から実行する（OWNERを自分のアカウント名に置換）。`setup --github --auth env --repo OWNER/context-foundry-data --apply` で保存先を記憶することもできます。

### Mac（ターミナル）

```sh
python3 skills/context-foundry/scripts/context.py --profile mac-m1max github status --repo OWNER/context-foundry-data
python3 skills/context-foundry/scripts/context.py --profile mac-m1max github push --repo OWNER/context-foundry-data
# 保存先と全履歴を確認・同意した場合のみ:
python3 skills/context-foundry/scripts/context.py --profile mac-m1max github push --repo OWNER/context-foundry-data --apply --confirm-history
```

### Windows（PowerShell）

```powershell
python skills/context-foundry/scripts/context.py github list --repo OWNER/context-foundry-data
python skills/context-foundry/scripts/context.py --profile mac-m1max github pull --repo OWNER/context-foundry-data
# 取り込みに同意した場合のみ:
python skills/context-foundry/scripts/context.py --profile mac-m1max github pull --repo OWNER/context-foundry-data --apply
python skills/context-foundry/scripts/context.py --profile mac-m1max context --task speed-up
```

取り込んだMacのプロファイルをWindowsの実機情報で上書きしない。Windows自身の情報は windows-rtx3060 のように別IDを選び、同じ手順で共有する。既存IDは profiles で確認する。必要なPCだけを取り込む。

## 同期状態と競合

| 状態 | 意味・操作 |
| --- | --- |
| empty | 両側になし |
| local-only | 初回アップロードが可能 |
| remote-only | 初回取り込みが可能（init不要） |
| in-sync | 内容同一。applyで同期状態を確立・修復可能 |
| local-ahead | 共通状態からローカルだけ変更。push可能 |
| remote-ahead | リモートだけ変更。pull可能 |
| conflict | 双方変更、初回の同名差異、以前同期した側の消失など。上書き拒否 |

同期状態にリポジトリID、ブランチ、最後に一致した内容のSHA-256、Git blob SHAを記録する。ローカルのロックと原子的書き込み、GitHub Contents APIの既存blob SHA条件を使用する。認証失敗・通信中断時の自動再送は行わない。分散トランザクションではないため、失敗後はstatusで状態を再確認する。比較は確認時点の状態であり、他端末の後続更新は次回のstatusで確認する。

競合時は両方を保持する。別の空の --store（Git外）に同じIDをpullして比較し、必要な観測だけを確認し直しsetで再記録する。新ストアを今後の作業先として選べば、衝突した旧ローカル情報を消さずに作業を続けられる。生JSONの世代や同期状態を手動で改変しない。同期先やブランチを変更する場合も別のストアを使用する。

## 削除・プライバシー

forget --apply はローカルの情報と依存履歴を消すだけ。GitHubの現在のJSONやコミット履歴は変更しない。削除後のプロファイルをpushしても過去のコミットは残る。ほかのPCにも古いコピーが残り得る。完全な削除を保証しない。登録前に全履歴（show）と保存先を確認する。AI提供元に情報が送信され得る点も変わらない。認証トークンは保存・出力しない設計だが、OSやAIの実行環境自体を隔離する機能ではない。

参考: [GitHub Contents API](https://docs.github.com/en/rest/repos/contents)、[Repository limits / Integrations](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits)。
