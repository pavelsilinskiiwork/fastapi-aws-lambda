# FastAPI on AWS Lambda

[![CI](https://github.com/pavelsilinskiiwork/fastapi-aws-lambda/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/pavelsilinskiiwork/fastapi-aws-lambda/actions/workflows/ci.yml)

A small FastAPI service deployed to **AWS Lambda as a container image behind a public Function URL**, by a GitHub Actions workflow that authenticates with **OpenID Connect (no AWS access keys stored anywhere)** and then **proves that the commit it just built is the one answering requests**. The service is tiny on purpose; the deployment around it is the project.

```
Actions tab → deploy-aws (branch main)
   1. GitHub OIDC → temporary AWS credentials for a role that can only act on this repository's resources
   2. build deploy/aws/Dockerfile with the commit baked in, push to ECR
   3. aws cloudformation deploy deploy/aws/service.yaml  (function, execution role, log group, function URL)
   4. scripts/smoke_test.py polls the function URL until /version reports this commit and /health is ok
```

**Status: not deployed yet.** The templates, the image and the workflow are checked in CI; I have not yet run the deployment in a real AWS account. This line changes when I have, with the date.

## Design choices

| Choice | Why |
|---|---|
| Lambda container image + Function URL | Costs next to nothing at demo traffic. AWS closed App Runner to new customers on 30 April 2026, so it was not an option. |
| [Lambda Web Adapter](https://github.com/awslabs/aws-lambda-web-adapter) in the image | `main.py` runs unchanged; the adapter turns invocations into HTTP requests. Outside Lambda it does not start, so the image also runs with plain `docker run` (that is how CI tests it). |
| OIDC role, not access keys | The role trusts only `repo:pavelsilinskiiwork/fastapi-aws-lambda` on `main`. Nothing long-lived can leak from GitHub. |
| Narrow role permissions | Only this ECR repository, this function, its execution role (and `iam:PassRole` to Lambda only) and its log group. No wildcard actions. |
| Two Lambda permissions on the URL | Since October 2025 a public function URL needs both `InvokeFunctionUrl` and `InvokeFunction` (the second restricted to calls through the URL). |
| Commit baked into the image | `/version` reports exactly what was built; the deploy step is not "done" until the URL reports the commit. |
| `--provenance=false --sbom=false` | Lambda rejects images with attestation manifests. |
| Deploy is manual | `workflow_dispatch` only: no surprise deployments, no cost from a forgotten pipeline. |

## What CI checks (no AWS account needed)

- `cfn-lint` on both CloudFormation templates.
- The Lambda image builds, starts, and reports the commit on `/version` with `/health` ok.
- Unit tests of the app and of the smoke-test script (old version still answering, service unreachable, new commit live but unhealthy, timeout).
- Tests on the templates: the role trusts one repository and branch, has no wildcard permissions, IAM actions are limited to the Lambda execution role, the URL has both permissions, the workflow stores no keys.

## Set up and tear down

[`docs/aws-deploy.md`](docs/aws-deploy.md): budget alert first, a one-time bootstrap stack (ECR repository and the GitHub role), two repository variables, then run the workflow. It ends with the teardown commands.

## Run locally

```bash
pip install -r requirements-dev.txt
python -m pytest
docker build -f deploy/aws/Dockerfile --build-arg GIT_SHA=local -t fastapi-aws-lambda .
docker run --rm -p 8080:8080 fastapi-aws-lambda      # then: curl localhost:8080/version
```

## Limitations

- The function URL is public and has no authentication, because the service has nothing private. Anyone with the URL can call it; there is no rate limiting or WAF. That is why the runbook starts with a budget alert and ends with a teardown.
- One environment, no staging, no automated rollback (redeploy an earlier commit by running the workflow from it).
- The IAM policy was written without a real run. If the first deployment shows an `AccessDenied`, the missing action gets added and the bootstrap stack redeployed.
- Cold starts are not measured or tuned.
