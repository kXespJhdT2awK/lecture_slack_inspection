import aws_cdk as core
import aws_cdk.assertions as assertions
import pytest

from stacks.infra_stack import InfraStack


def _make_template(**context) -> assertions.Template:
    """共通のスタックテンプレートを生成するヘルパー"""
    app = core.App(context=context)
    stack = InfraStack(app, "infra")
    return assertions.Template.from_stack(stack)


def test_lambda_functions_created():
    template = _make_template()
    image_functions = template.find_resources("AWS::Lambda::Function", {
        "Properties": {"PackageType": "Image"},
    })
    assert len(image_functions) == 6
    template.has_resource_properties("AWS::Lambda::Function", {
        "PackageType": "Image",
        "ImageConfig": {
            "Command": ["app_inspect.handler.lambda_handler"]
        },
    })
    template.has_resource_properties("AWS::Lambda::Function", {
        "PackageType": "Image",
        "ImageConfig": {
            "Command": ["app_alert.handler.lambda_handler"]
        },
    })


def test_lambda_a_environment_variables():
    """Lambda A (app_inspect) の環境変数にSSMパラメータ名が設定されていることを確認"""
    template = _make_template()
    template.has_resource_properties("AWS::Lambda::Function", {
        "PackageType": "Image",
        "ImageConfig": {"Command": ["app_inspect.handler.lambda_handler"]},
        "Environment": {
            "Variables": assertions.Match.object_like({
                "SLACK_INSTALLATION_PARAM_PREFIX": {"Ref": "SlackInstallationParamPrefix"},
                "SLACK_SIGNING_SECRET_PARAM_NAME": {"Ref": "SlackSigningSecretParamName"},
                "OPENAI_API_KEY_PARAM_NAME": {"Ref": "OpenAIApiKeyParamName"},
                "NOTION_API_KEY_PARAM_NAME": {"Ref": "NotionApiKeyParamName"},
                "DETECTION_MODE": {"Ref": "DetectionMode"},
            })
        },
    })


def test_apigw_created():
    template = _make_template()
    template.has_resource_properties("AWS::ApiGateway::RestApi", {
        "Name": "slack-bot-api",
        "EndpointConfiguration": assertions.Match.absent(),
    })


def _bedrock_statements_by_role(template: assertions.Template) -> dict:
    statements_by_role = {}
    for policy in template.find_resources("AWS::IAM::Policy").values():
        properties = policy["Properties"]
        statements = [
            statement
            for statement in properties["PolicyDocument"]["Statement"]
            if "bedrock:" in str(statement["Action"])
        ]
        if statements:
            for role in properties["Roles"]:
                statements_by_role.setdefault(role["Ref"], []).extend(statements)
    return statements_by_role


def test_default_stack_has_no_bedrock_permissions():
    template = _make_template()
    template.has_parameter("DetectionMode", {
        "Default": "auto",
        "AllowedValues": ["auto", "llm_score", "decisions", "luna"],
    })
    assert _bedrock_statements_by_role(template) == {}


@pytest.mark.parametrize(("context", "model_id", "region", "destinations"), [
    (
        {"DETECTION_MODE": "bedrock"},
        "us.amazon.nova-lite-v1:0", "us-east-1", ("us-east-1", "us-east-2", "us-west-2"),
    ),
    (
        {"DETECTION_MODE": "bedrock_translate_or"},
        "us.amazon.nova-lite-v1:0", "us-east-1", ("us-east-1", "us-east-2", "us-west-2"),
    ),
    (
        {"DETECTION_MODE": "bedrock_translate_or_v2"},
        "us.amazon.nova-lite-v1:0", "us-east-1", ("us-east-1", "us-east-2", "us-west-2"),
    ),
    (
        {"DETECTION_MODE": "bedrock_translate_or_v3"},
        "us.amazon.nova-lite-v1:0", "us-east-1", ("us-east-1", "us-east-2", "us-west-2"),
    ),
    (
        {
            "DETECTION_MODE": "bedrock_multilingual",
            "BEDROCK_MODEL_ID": "us.amazon.nova-micro-v1:0",
            "BEDROCK_REGION": "us-west-2",
        },
        "us.amazon.nova-micro-v1:0", "us-west-2", ("us-east-1", "us-east-2", "us-west-2"),
    ),
    (
        {"DETECTION_MODE": "bedrock", "BEDROCK_REGION": "us-west-1"},
        "us.amazon.nova-lite-v1:0", "us-west-1", ("us-east-1", "us-east-2", "us-west-2", "us-west-1"),
    ),
])
def test_bedrock_detector_environment_and_iam(context, model_id, region, destinations):
    template = _make_template(**context)
    roles = set()
    for app in ("app_inspect", "app_batch"):
        resources = template.find_resources("AWS::Lambda::Function", {
            "Properties": {
                "ImageConfig": {"Command": [f"{app}.handler.lambda_handler"]},
                "Environment": {"Variables": {
                    "DETECTION_MODE": context["DETECTION_MODE"],
                    "BEDROCK_MODEL_ID": model_id,
                    "BEDROCK_REGION": region,
                    "OPENAI_API_KEY_PARAM_NAME": assertions.Match.absent(),
                }},
            },
        })
        assert len(resources) == 1
        function = next(iter(resources.values()))
        roles.add(function["Properties"]["Role"]["Fn::GetAtt"][0])

    assert len(roles) == 2
    statements_by_role = _bedrock_statements_by_role(template)
    assert statements_by_role.keys() == roles
    profile_arn = {"Fn::Join": ["", [
        "arn:", {"Ref": "AWS::Partition"}, f":bedrock:{region}:",
        {"Ref": "AWS::AccountId"}, f":inference-profile/{model_id}",
    ]]}
    foundation_arns = [
        {"Fn::Join": ["", [
            "arn:", {"Ref": "AWS::Partition"},
            f":bedrock:{destination}::foundation-model/{model_id.removeprefix('us.')}",
        ]]}
        for destination in destinations
    ]
    for statements in statements_by_role.values():
        assert statements == [
            {"Action": "bedrock:InvokeModel", "Effect": "Allow", "Resource": profile_arn},
            {
                "Action": "bedrock:InvokeModel", "Effect": "Allow", "Resource": foundation_arns,
                "Condition": {"StringEquals": {"bedrock:InferenceProfileArn": profile_arn}},
            },
        ]
    policies = template.find_resources("AWS::IAM::Policy")
    assert all("OpenAIApiKeyParamName" not in str(policy) for policy in policies.values())


def test_unsupported_profile_region_fails_synth():
    with pytest.raises(ValueError, match="Unsupported BEDROCK_MODEL_ID and BEDROCK_REGION"):
        _make_template(
            DETECTION_MODE="bedrock",
            BEDROCK_MODEL_ID="us.amazon.nova-micro-v1:0",
            BEDROCK_REGION="us-west-1",
        )
