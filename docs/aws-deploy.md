# Deploying to AWS Lambda

Commands are for Windows `cmd` with the AWS CLI v2; on Linux or macOS they are the same with `/` instead of `\`. Region used below: `us-east-1`. Allow 1 to 2 hours the first time.

**Cost.** At demo traffic this costs cents or nothing: Lambda's free tier covers 1 million requests and 400,000 GB-seconds a month, a 150 MB image in ECR is a few cents a month at most (free for the first 12 months on a new account), and logs are kept 14 days. The function URL is public, so set the budget alert first and delete everything when you no longer need it (teardown below).

## 1. Account and budget alert

1. Use an AWS account with MFA on the root user. Do not use the root user for the steps below.
2. Billing and Cost Management → Budgets → Create budget → *Monthly cost budget*, amount 5 USD, email alert at 80%.

## 2. A temporary admin for the one-time setup

IAM → Users → create `setup-admin` → attach `AdministratorAccess` → Security credentials → create an access key (CLI). Then:

```bat
aws configure
aws sts get-caller-identity
```

Delete this access key when you finish step 3; the pipeline itself never uses keys.

## 3. One-time bootstrap: ECR repository and the GitHub role

```bat
cd path\to\fastapi-aws-lambda
aws cloudformation deploy --stack-name fastapi-aws-lambda-bootstrap --template-file deploy\aws\bootstrap.yaml --capabilities CAPABILITY_NAMED_IAM --region us-east-1
aws cloudformation describe-stacks --stack-name fastapi-aws-lambda-bootstrap --region us-east-1 --query "Stacks[0].Outputs" --output table
```

If it fails with *already exists* for the OIDC provider, your account already has the GitHub provider. Re-run with:

```bat
aws cloudformation deploy --stack-name fastapi-aws-lambda-bootstrap --template-file deploy\aws\bootstrap.yaml --capabilities CAPABILITY_NAMED_IAM --region us-east-1 --parameter-overrides CreateOidcProvider=false ExistingOidcProviderArn=arn:aws:iam::<ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com
```

## 4. Tell GitHub which role to use

Repository → Settings → Secrets and variables → Actions → **Variables** (not secrets):

| Name | Value |
|---|---|
| `AWS_ROLE_ARN` | the `RoleArn` output from step 3 |
| `AWS_REGION` | `us-east-1` |

## 5. Deploy

Actions → **deploy-aws** → Run workflow (branch `main`). The last step passes only when the function URL reports this commit on `/version` and `ok` on `/health`. The URL is in the job summary; check it yourself:

```bat
curl https://<id>.lambda-url.us-east-1.on.aws/version
```

## If something fails

| Symptom | Likely cause |
|---|---|
| `Repository variable AWS_ROLE_ARN is not set` | step 4 not done, or typed as a secret instead of a variable |
| `Not authorized to perform sts:AssumeRoleWithWebIdentity` | the workflow was not run from `main`, or the repo name in the role's trust differs from yours |
| `AccessDenied` on a CloudFormation, Lambda or IAM action | the role in `bootstrap.yaml` lacks one action: send the exact message, add the action, redeploy the bootstrap stack |
| stack in `ROLLBACK_COMPLETE` | first create failed; `aws cloudformation delete-stack --stack-name fastapi-aws-lambda-service --region us-east-1`, then run the workflow again |
| `image manifest ... media type is not supported` | the image has attestation manifests; the workflow builds with `--provenance=false --sbom=false` for that reason |
| function URL answers 403 | the two public permissions (`InvokeFunctionUrl` and `InvokeFunction` via URL) are missing from the stack |

## Teardown

```bat
aws cloudformation delete-stack --stack-name fastapi-aws-lambda-service --region us-east-1
aws cloudformation wait stack-delete-complete --stack-name fastapi-aws-lambda-service --region us-east-1
aws cloudformation delete-stack --stack-name fastapi-aws-lambda-bootstrap --region us-east-1
aws cloudformation wait stack-delete-complete --stack-name fastapi-aws-lambda-bootstrap --region us-east-1
```

The repository is emptied automatically on deletion. Then delete the `setup-admin` user and its access key, and remove the two repository variables.
