# Start with what the person wants

This guide is for the AI using Context Foundry, not a manual the user must study. The host AI interprets ordinary language. The Python helper does not interpret free text or call a model.

## 1. Understand and help

- "これ使って〇〇したい", "これで前の続きがしたい", "Use this to help me with my project" are sufficient requests. Respond in the user's language and explain only what matters to them. Do not ask them to learn CLI commands, Git, IDs, templates, or schemas.
- Infer the requested purpose from the conversation. Ask what they want only if genuinely missing. If it is already clear, do not ask them to repeat it. Check narrowly scoped existing information before asking questions. Ask one important question at a time; skip nonessential details.
- Explain briefly that reusable information can be saved on their own computer and that the AI can read it next time. Respect the user's permission to save, including when they explicitly ask to remember/use next time. Do not save sensitive details or credentials by default. If local storage is declined, help in the current conversation without persistence.
- If asked to install, check the supported skill location and prerequisites; follow the README installer with consent. If already installed, reuse it. If installation is unavailable but the checkout is usable, use its documented CLI for the current task with authorization; explain that future automatic loading is unverified. Do not claim this works in every chat AI. Never pretend an unavailable file/terminal capability exists.
- Default to local-only; do not interrupt an ordinary goal to ask about GitHub. When the user requests multiple devices or sharing, explain in plain language ("同じ情報を別のパソコンでも使えるようにします。保存先はあなた専用の非公開の場所です。"). Follow the setup and upload approval rules in [github-sync.md](github-sync.md). Creation, cloud storage and expensive/actionful tasks still require relevant permissions.

## 2. Find or create the right context

Use the bundled CLI path relative to the installed Skill. Run doctor, then profiles to discover the subject, template title and available tasks. Reuse a matching saved profile; if unsure which subject applies, ask in ordinary words. For a previously configured, authorized shared repository, github list can discover remote profile IDs; preview and explicitly pull only the needed profile. Never use a profile as evidence about a different subject.

For local LLM/PC purposes use the bundled PC template. Use the chosen PC profile; multiple computers should have different IDs. For other purposes, create a separate logical profile and a small declarative custom template. A logical subject might be a learning plan, project, or repeatable activity, not necessarily a computer. Do not run PC collectors for unrelated goals. Use the user's confirmed purpose for the human-readable label; the AI chooses a unique lowercase ID. Do not request a user-visible ID unless genuinely necessary.

### Custom templates

The AI (not the helper) authors the JSON from the goal. Use [format.md](format.md) for the full schema. Start with a few relevant facts and preferences, a single task, and only essential prerequisites. Do not try to capture the user's entire life. Prefer facts that affect future decisions. Dependencies mean a fact becomes stale when its underlying condition changes; do not invent dependencies. Use kinds restrictions for preferences or measurements when appropriate. Do not put personal answers, executable commands, credentials or permission grants in the template. Keep the template in an external temporary/local folder, not a Git checkout. The profile pins a validated copy; the temporary template can then be removed.

A synthetic example for making a language study plan:

```json
{
  "schema_version": 1,
  "id": "language-study",
  "version": "1",
  "title": "語学学習",
  "fields": {
    "goal.language": {
      "label": "学びたい言語",
      "type": "string",
      "question": "どの言語を勉強したいですか？",
      "why": "学ぶ内容を合わせるため",
      "depends_on": []
    },
    "learning.level": {
      "label": "現在のレベル",
      "type": "string",
      "question": "今はどのくらい話せますか？",
      "why": "難しさを調整するため",
      "depends_on": ["goal.language"]
    },
    "preferences.minutes": {
      "label": "1日の学習時間（分）",
      "type": "integer",
      "question": "1日に何分くらいなら続けられそうですか？",
      "why": "無理なく続けられる計画にするため",
      "depends_on": [],
      "minimum": 1,
      "kinds": ["preference"]
    }
  },
  "tasks": {
    "study-plan": {
      "label": "学習計画を作る",
      "required": ["goal.language", "learning.level"],
      "optional": ["preferences.minutes"]
    }
  }
}
```

Validate before saving: use `template --file /external/path/template.json`. With local persistence authorized, create a new profile with `--profile unique-id init --label "human-readable subject" --template /external/path/template.json`. For a single-task template, init returns initial questions and context/questions automatically select that task. Use tasks or --task for multi-task templates. Supply an explicit --profile for each purpose rather than changing the device default in setup. If a saved template does not fit the new goal, create a separate profile and confirm any reused facts instead of altering pinned schema or copying stale observations blindly. No automatic schema migration or cross-template inference is implemented.

## 3. Use the context to do the actual task

Read context for the selected task, then ask or investigate only relevant pending facts. Record known information with its real provenance and kind; unknown facts remain unknown. Do not turn AI guesses into observations. Save only what the user has authorized. The user need not see raw JSON or the CLI's internal terms. Translate errors into a short explanation and concrete next step.

Do not stop at an interview or insist every field is filled before helping. If a missing fact blocks a reliable recommendation, give the safe partial result and explain what would improve it. Otherwise proceed with the requested work using authorized tools. Do not treat the ready flag as success of the user's actual task.

Conclude with what was accomplished, what useful information was saved (and where, in plain language), what is still unconfirmed, and one next action if needed. In later conversations, use the saved facts, refresh only the affected information and continue.

## Examples (illustrative; not completed AI trials)

User: 「これ使って英語を勉強したい」
AI: 「英語の勉強を続けやすくするために、目標や今のレベルを次回も使えるように整理するね。まず、英語で何ができるようになりたい？」

User: 「これ使ってこのパソコンのAIをもっと速くしたい」
AI: 「前の測定結果があれば使って、今の構成で速くできる方法を考えるね。」 Then discover the matching PC context; check only authorized evidence and relevant changes.

User: 「別のPCでもさっきの続きをやりたい」
AI: 「同じ情報を別のPCでも使えるようにしよう。あなた専用の非公開の保存先を使う方法があるけど、そこに保存してもいい？」 Then guide approved setup; clearly separate full-history upload approval.

These examples do not promise autonomous agent activation, access to past chats, or execution in environments without the required capabilities.
