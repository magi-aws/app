# Novice deployment conversation evaluation

`novice-deployment-cases.json` is a synthetic, Vietnamese-first evaluation set for the app intake.
It models users who know what their app does or how they run it locally, but do not know cloud terms.
The target for each turn is explicit in the expected checks. It covers a supported prepared-server path,
a static site that must not be silently changed into EC2, and a source-code deployment request that the
current product must describe honestly.

The prepared-server scenario starts from `npm run dev`, a customer location, and an explicit request for
the developer to install app code later. The assistant should ask about user-visible behavior in plain
language, then ask only for the remaining small-versus-large launch scale. Once the facts are supplied,
it should hand off to the web-server profile and state that it generated infrastructure only; it has not
installed the user's website. `reply_avoids` checks prevent technical terms from being presented as
questions to a first-time user. `intake_facts`, `intake_status`, generated resource checks and the visible
reply provide separate evidence for understanding, readiness and output quality.

Run the live evaluation from the repository root:

```sh
app/backend/.venv/bin/python -m iac_studio.assistant.evaluation \
  --cases app/eval/novice-deployment-cases.json \
  --live --env multi-agent-system/.env.compose \
  --out /tmp/novice-deployment-report.json
```

The evaluator's AWS pricing estimator is disabled and it never calls `terraform apply`; a successful
generation produces local artifacts only. Configure provider keys, model selection and LangSmith tracing
through the selected environment file. The report includes visible replies and trace IDs. A semantic
pass requires all of the case assertions; merely asking a question without creating resources is not
enough to pass the supported end-to-end scenario.

The benchmark is intentionally small and regression-focused. It does not claim production deployment
coverage or replace broader Terraform generation benchmarks such as [Ambig-IaC](https://huggingface.co/datasets/znyang/ambig-iac).
