# Context Foundry

**AIに毎回同じ説明をしなくていいようにする仕組み。**

## 使い方：AIにやりたいことを伝えるだけ

このリポジトリのURLと、やりたいことを、ファイルを操作できるAIに送ってください。専門用語やコマンドを覚える必要はありません。

> https://github.com/51mns/context-foundry  
> これ使って、僕のパソコンでAIを一番速く動かしたい。

ほかにも、例えば次のように頼めます。

- これ使って、英語の勉強を続けたい。
- これ使って、アプリ開発の情報を次のチャットでも使いたい。
- これ使って、別のパソコンでも前の続きから作業したい。

AIは目的に合わせて必要な情報を整理し、すでに分かっていることは聞き直さず、確認が必要なことだけ質問します。PC・ローカルAI向けの枠は同梱済みで、ほかの目的ではAIが新しい情報の枠を作成できます。情報の整理だけで終わらず、依頼された作業もできる範囲で進めます。

保存は初めから自分の端末内が基本です。別のパソコンでも使いたい場合のみ、AIが本人専用の非公開GitHub保存先を案内します。作成や送信には確認が必要です。

**利用条件:** Codex・Claude Code・HermesAgentなど、リポジトリを読めてファイルを操作し、Pythonを実行できるAI環境が必要です。すべてのチャットAIで導入できるわけではありません。元のリポジトリが非公開の場合は閲覧権限が必要です。

[AI向けの使い方・目的に合わせた情報の整理](skills/context-foundry/references/goals.md)

---

## 仕組み・手動操作（開発者・AI向け）

試作版 v0.2.0。Codex・Claude Code・HermesAgentなど、ローカルファイルを読み書きしPythonを実行できるAI向けです。利用するAIが会話を担当し、このリポジトリのプログラムが記録・検証・更新判定を担当します。

- Python 3.10以上。追加のPythonパッケージ、独自AI APIキー、サーバー、常駐プロセスは不要です。GitHub同期を選ぶ場合のみGitHub認証と通信が必要です。
- PC・ローカルLLM用の枠を同梱。別の目的ではAIが検証可能な独自の枠を作成し、目的ごとに別の保存領域を使えます。
- この仕組み自体はMITライセンスです。利用するAIサービスの料金は別です。
- 個人データは既定で利用者のPCに保存します。希望する場合のみ、自分の独立した非公開GitHubリポジトリに同期できます。クラウドAIに読ませる情報は、そのAI提供元に送信され得ます。

## まずデモを試す

```sh
git clone https://github.com/51mns/context-foundry.git
cd context-foundry
python3 skills/context-foundry/scripts/context.py demo
```

デモは架空データだけを使います。PC調査や推論は実行せず、一時ディレクトリは終了時に削除します。

```json
{
  "before_ready": true,
  "after_ready": false,
  "changed_model": "model-b",
  "old_speed_excluded": true,
  "hardware_still_current": true,
  "old_result_retained_for_history": true
}
```

出力の抜粋です。モデル変更後、以前の速度とモデル固有の設定は再確認対象になります。メモリ容量など無関係な情報は引き続き利用でき、以前の測定値は履歴に残ります。

## AIによる導入・手動インストール

AIは最初に[SKILL.md](skills/context-foundry/SKILL.md)と[目的に合わせた導入ガイド](skills/context-foundry/references/goals.md)を読み、利用者の言葉から目的を判断します。必要なら下記の導入手順を使います。複数PCで使う場合は[初回セットアップ](skills/context-foundry/references/github-sync.md#初回セットアップ)の `setup` を利用します。認証が必要な場合は利用者が安全にログインします。

手動導入もできます。最初は予定を表示し、`--apply`でコピーします。

```sh
# Codex: ~/.agents/skills/context-foundry
python3 tools/install_skill.py --agent codex
python3 tools/install_skill.py --agent codex --apply

# Claude Code: ~/.claude/skills/context-foundry
python3 tools/install_skill.py --agent claude
python3 tools/install_skill.py --agent claude --apply

# HermesAgent: ~/.hermes/skills/context-foundry
python3 tools/install_skill.py --agent hermes
python3 tools/install_skill.py --agent hermes --apply

# その他のAI: そのAIが公式に対応するSkillディレクトリを指定
python3 tools/install_skill.py --agent custom --skills-dir /absolute/path/to/skills --apply
```

既存の同名Skillは上書きしません。独自の配置先には`--skills-dir`を指定できます。新しい会話でCodexは`$context-foundry`、Claude Code・HermesAgentは`/context-foundry`を明示し、発見できるか確認してください。読み込み方法は利用環境にも依存します。自動呼び出しや、すべてのAIでの同じ動作を保証するものではありません。HermesAgentの配置先は[公式Skillsガイド](https://hermes-agent.nousresearch.com/docs/user-guide/features/skills)を参照してください。独自プロファイルを使う場合は実際の配置先を指定します。

初回の依頼例:

> このPCでローカルLLMを使いたい。必要なことを聞いて、PCから確認できる情報は調べ、次回にも使えるように保存して。

次回の依頼例:

> 保存した前提を使って、今のモデルの高速化を考えて。まず保存先と対象PCを確認して。

変更時の依頼例:

> モデルを変更したので、その影響を受ける情報だけ更新して。

## 用意した操作

| 操作 | 内容 |
|---|---|
| `setup` | 初回設定をプレビューし、任意で専用非公開リポジトリの作成・端末プロファイルの登録・保存先の記憶を行う |
| `init` | 対象と枠を指定して保存領域を作る |
| `collect` | OS・CPU・メモリなど限定した項目を読み取り、結果をプレビューする |
| `questions` | 今の目的で不足する項目と質問理由を出す。質問文を使う対話はAIが担当する |
| `set` | 根拠、情報の種類、確認日時とともに記録・訂正する |
| `context` | 今回使える情報と、その条件、再確認が必要な項目を返す |
| `profiles` / `tasks` | 保存済みの対象と目的を探す |
| `template --file` | AIが作った情報の枠を検証する |
| `show` / `verify` | 保存内容・履歴を表示する／形式を検査する |
| `forget` | 指定項目と依存する記録の削除範囲を示し、`--apply`で実行する |
| `doctor` / `demo` | 導入資源を点検する／架空データの動作を試す |

同梱PC用の目的は`choose-model`（モデル選び）、`speed-up`（高速化）、`compare-speed`（測定条件を含む比較）です。別用途ではAIが宣言的な枠と目的を作成できます。単一目的の枠では`--task`を省略できます。`ready`はその枠の前提がそろったことだけを表し、モデルの動作やタスク成功を保証しません。

通常の`context`は不確かな値を利用可能な情報から除外します。取得した事実、本人申告、希望、AIの推定、未確認を区別します。測定値にはモデル・ソフト・設定・入力長・キャッシュ状態などの条件が必要です。推論やベンチマークを自動実行する機能はありません。

詳しい引数と例は[操作ガイド](skills/context-foundry/references/commands.md)、データの意味は[形式の説明](skills/context-foundry/references/format.md)を参照してください。

## 複数PC・GitHub同期（任意）

v0.2.0では各PCのプロファイルを独立した非公開リポジトリで共有できます。専用サーバーは不要で、普段の操作は引き続きオフラインです。

`profiles`でローカル一覧、`github list`でリモート一覧を確認できます。各PCには異なるIDを使用してください。同期先はSkill本体と別の、各利用者自身の非公開リポジトリです。初回の `setup` で保存先を記憶すれば次回から `--repo` を省略できます。同期は明示的な操作のみ。両側の編集が衝突した場合は停止し、強制上書きや自動マージは行いません。

**同期するプロファイルは履歴を含む平文です。GitHubのコミット履歴には削除した情報も残り得ます。** 機密情報や完全削除が必要な情報はローカル専用にしてください。

セットアップ、認証、操作例、競合時の扱いは[GitHub同期ガイド](skills/context-foundry/references/github-sync.md)を参照してください。

## 保存と権限

| OS | 標準保存先 |
|---|---|
| macOS | `~/Library/Application Support/context-foundry` |
| Linux | `$XDG_STATE_HOME/context-foundry`、未設定なら`~/.local/state/context-foundry` |
| Windows | `%LOCALAPPDATA%/context-foundry` |

`--store`で変更できますが、Gitチェックアウト内への保存は拒否します。公開するSkillと記入済みデータを分離し、プロファイルのJSONを正本にします。GitHub同期時もローカルプロファイルと同期状態はGitチェックアウト外に保持します。書き込みはロックとファイルの置き換えで行い、途中失敗による破損を防ぎます。

CPU・メモリの自動取得は現時点でmacOS向けです。他のOSでも会話、手入力、記録・更新判定は利用できます。OS・CPU方式は他OSでも取得可能です。ソフト・モデル・設定は、許可された資料や本人の回答を使います。

この補助プログラムが実行する調査は固定されています。公開枠に任意のコマンドを追加することはできません。ただし、Skillを読むAI自体の操作権限を制御するサンドボックスではありません。秘密情報の検査も補助的なもので、検出の完全性は保証しません。

`forget --apply`は対象フィールドと、それに依存するフィールドの全履歴を管理下のプロファイルから削除します。プレビューで範囲を確認できます。元に戻すバックアップは作りません。GitHubの現在のコピーやコミット履歴、AIの会話履歴、外部へコピーしたファイル、OSのバックアップは対象外です。

アンインストールは導入した`context-foundry` Skillフォルダだけを取り除きます。個人データはそのまま残るため、データ削除は別に行ってください。

## 開発と検証

```sh
python3 -m unittest discover -s tests -v
python3 skills/context-foundry/scripts/context.py demo
```

テストでは、モデル・ソフト変更、依存関係、測定条件、未確認・推定、日時、削除、原子的保存、更新の競合、不正な枠、CLI、コピー後のSkill実行を確認します。GitHub ActionsでPython 3.10/3.14と複数OSを検証します。

実際のCodex/Claude Codeの別チャット間での自動呼び出し、初心者の使いやすさ、通常のMarkdown保存に対する優位性は、別途実利用での確認が必要です。CLIの別プロセスから同じデータを利用できるテストと、実際のAIの会話をまたぐテストは区別します。

複数の枠の合成、枠の自動移行、常時監視、自動同期、暗号化、GUIは今後の検討対象です。GitHub同期のモック検証と実環境の検証は区別します。新しい用途への対応はAIが作る枠の品質に依存します。実際の初心者による導入や、自然文だけで異なるAIが一連の作業を完了できるかは今後の検証対象です。
