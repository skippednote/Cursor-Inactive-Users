# Cursor access tracker

SAM app: Cursor inactive-users report, scheduled to Slack (weekly + 1st of month).

## Prerequisites

- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) installed and configured
- Cursor API key (team/admin)
- Slack Incoming Webhook URL

## Deploy

```bash
sam build
sam deploy --guided
```

When prompted: set `CursorApiKey` and `SlackWebhookUrl`. For later deploys:

```bash
sam deploy --parameter-overrides CursorApiKey=... SlackWebhookUrl=...
```

To avoid passing secrets on the CLI, store them in SSM Parameter Store (SecureString) or Secrets Manager and reference them in `template.yaml`.

## Local invoke

`sam local invoke` runs in a container and does **not** read your shell `.env`. Pass env vars with `--env-vars`:

1. Copy the example and add your secrets:
   ```bash
   cp env.json.example env.json
   # Edit env.json: set CURSOR_API_KEY and SLACK_WEBHOOK_URL (env.json is gitignored)
   ```

2. Invoke with the env file:
   ```bash
   sam build
   sam local invoke InactiveReportFunction --event - --env-vars env.json <<< '{"days": 7}'
   sam local invoke InactiveReportFunction --event - --env-vars env.json <<< '{"days": 30}'
   ```

The key in `env.json` must be the function’s logical ID: `InactiveReportFunction`.

## Schedule

| Rule                         | When              | Event    |
|-----------------------------|-------------------|----------|
| `cursor-inactive-report-7d` | Every Monday 00:00 UTC | `{"days": 7}`  |
| `cursor-inactive-report-30d` | 1st of month 00:00 UTC | `{"days": 30}` |

Slack message: plain text, bullet list of inactive users + total count.
