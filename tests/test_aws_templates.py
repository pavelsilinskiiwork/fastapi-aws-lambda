"""The AWS deployment is not run in CI (it needs an AWS account), so these tests guard what matters:
who can assume the role, what the role may do, and that the public URL is configured as AWS now requires."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
AWS = ROOT / "deploy" / "aws"


class Loader(yaml.SafeLoader):
    """Reads CloudFormation shorthand tags (!Ref, !Sub, ...) as {"Ref": ...}, {"Sub": ...} mappings."""


def _tag(loader, suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return {suffix: loader.construct_scalar(node)}
    if isinstance(node, yaml.SequenceNode):
        return {suffix: loader.construct_sequence(node, deep=True)}
    return {suffix: loader.construct_mapping(node, deep=True)}


Loader.add_multi_constructor("!", _tag)


def load(name):
    return yaml.load((AWS / name).read_text(), Loader=Loader)


@pytest.fixture(scope="module")
def bootstrap():
    return load("bootstrap.yaml")["Resources"]


@pytest.fixture(scope="module")
def service():
    return load("service.yaml")["Resources"]


def test_the_role_trusts_only_this_repository_and_branch(bootstrap):
    trust = bootstrap["DeployRole"]["Properties"]["AssumeRolePolicyDocument"]["Statement"][0]
    conditions = trust["Condition"]["StringEquals"]
    sub = conditions["token.actions.githubusercontent.com:sub"]["Sub"]
    assert sub == "repo:${GitHubOrg}/${GitHubRepo}:ref:refs/heads/${GitHubBranch}"
    assert "*" not in sub
    assert conditions["token.actions.githubusercontent.com:aud"] == "sts.amazonaws.com"
    assert trust["Action"] == "sts:AssumeRoleWithWebIdentity"


def test_the_role_has_no_wildcard_permissions(bootstrap):
    policies = bootstrap["DeployRole"]["Properties"]["Policies"]
    assert "ManagedPolicyArns" not in bootstrap["DeployRole"]["Properties"]
    for policy in policies:
        for statement in policy["PolicyDocument"]["Statement"]:
            actions = statement["Action"] if isinstance(statement["Action"], list) else [statement["Action"]]
            assert not any(a == "*" or a.endswith(":*") for a in actions), statement
            # a wildcard resource is allowed only for the two actions AWS does not let you scope
            if statement["Resource"] == "*":
                assert set(actions) <= {"ecr:GetAuthorizationToken", "logs:DescribeLogGroups"}, statement


def test_iam_actions_are_limited_to_the_lambda_execution_role(bootstrap):
    for policy in bootstrap["DeployRole"]["Properties"]["Policies"]:
        for statement in policy["PolicyDocument"]["Statement"]:
            actions = statement["Action"] if isinstance(statement["Action"], list) else [statement["Action"]]
            if any(a.startswith("iam:") for a in actions):
                assert statement["Resource"]["Sub"].endswith("role/${GitHubRepo}-lambda"), statement
    pass_role = next(
        s
        for p in bootstrap["DeployRole"]["Properties"]["Policies"]
        for s in p["PolicyDocument"]["Statement"]
        if s["Action"] == "iam:PassRole"
    )
    assert pass_role["Condition"]["StringEquals"]["iam:PassedToService"] == "lambda.amazonaws.com"


def test_the_repository_scans_images_and_cleans_up(bootstrap):
    props = bootstrap["Repository"]["Properties"]
    assert props["ImageScanningConfiguration"]["ScanOnPush"] is True
    assert props["EmptyOnDelete"] is True and "LifecyclePolicy" in props


def test_the_public_url_has_both_permissions_AWS_requires(service):
    perms = [r["Properties"] for r in service.values() if r["Type"] == "AWS::Lambda::Permission"]
    assert {p["Action"] for p in perms} == {"lambda:InvokeFunctionUrl", "lambda:InvokeFunction"}
    invoke = next(p for p in perms if p["Action"] == "lambda:InvokeFunction")
    assert invoke["InvokedViaFunctionUrl"] is True  # the public invoke permission works only through the URL
    assert service["FunctionUrl"]["Properties"]["AuthType"] == "NONE"


def test_the_function_runs_the_image_and_reports_the_commit(service):
    props = service["Function"]["Properties"]
    assert props["PackageType"] == "Image" and props["Architectures"] == ["x86_64"]
    assert props["Environment"]["Variables"]["GIT_SHA"] == {"Ref": "GitSha"}
    assert service["LogGroup"]["Properties"]["RetentionInDays"] == 14


def test_the_lambda_image_matches_the_app():
    dockerfile = (AWS / "Dockerfile").read_text()
    main = (ROOT / "main.py").read_text()
    assert "ARG GIT_SHA" in dockerfile and "GIT_SHA" in main  # the commit the app reports is the one baked in
    port = re.search(r"\bPORT=(\d+)", dockerfile).group(1)
    assert port == "8080"  # the Web Adapter's default port
    assert "/lambda-adapter /opt/extensions/lambda-adapter" in dockerfile
    health = re.search(r"AWS_LWA_READINESS_CHECK_PATH=(\S+)", dockerfile).group(1)
    assert f'"{health}"' in main


def test_the_workflow_uses_oidc_and_stores_no_keys():
    text = (ROOT / ".github" / "workflows" / "deploy-aws.yml").read_text()
    workflow = yaml.safe_load(text)
    assert workflow[True] == {"workflow_dispatch": None}  # `on:` parses as True; manual runs only
    assert workflow["permissions"] == {"contents": "read", "id-token": "write"}
    assert "role-to-assume" in text and "secrets." not in text
    assert "AWS_SECRET_ACCESS_KEY" not in text and "AWS_ACCESS_KEY_ID" not in text
    assert "--provenance=false" in text  # Lambda rejects images with attestation manifests
