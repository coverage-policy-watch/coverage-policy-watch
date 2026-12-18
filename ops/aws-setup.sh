#!/bin/zsh
# aws-setup.sh — create or update the daily read in the project's AWS account.
#
# Run it with credentials for that account, or set AWS to a wrapper command
# that supplies them. Safe to run again: each step skips or updates what is
# already there. See ops/README.md.
#
#   AWS=aws ops/aws-setup.sh
#   ALERT_EMAIL=someone@example.org ops/aws-setup.sh   # adds a failure alert
set -e
AWS=(${=AWS:-aws})
export AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-us-east-1}
REGION=$AWS_DEFAULT_REGION
REPO=coverage-policy-watch/coverage-policy-watch
NAME=coveragepolicywatch
ACCT=$($AWS sts get-caller-identity --query Account --output text)
BUCKET="${NAME}-state-${ACCT}"
LOGS="/${NAME}/daily"
CLUSTER=$NAME
FAMILY="${NAME}-daily"
EXEC_ROLE="${NAME}-daily-execution"
TASK_ROLE="${NAME}-daily-task"
SCHED_ROLE="${NAME}-daily-scheduler"
APP_PREFIX="/${NAME}/github-app"
trust() { jq -n --arg s $1 '{Version:"2012-10-17",Statement:[{Effect:"Allow",Principal:{Service:$s},Action:"sts:AssumeRole"}]}'; }
role() {  # role NAME SERVICE
  $AWS iam get-role --role-name $1 >/dev/null 2>&1 || { $AWS iam create-role --role-name $1 --assume-role-policy-document "$(trust $2)" >/dev/null; CREATED=1; }
}

echo "== private bucket for the policy copies"
$AWS s3api head-bucket --bucket $BUCKET 2>/dev/null || $AWS s3api create-bucket --bucket $BUCKET >/dev/null
$AWS s3api put-public-access-block --bucket $BUCKET --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
$AWS s3api put-bucket-versioning --bucket $BUCKET --versioning-configuration Status=Enabled
$AWS s3api put-bucket-lifecycle-configuration --bucket $BUCKET --lifecycle-configuration \
  '{"Rules":[{"ID":"old-versions","Status":"Enabled","Filter":{},"NoncurrentVersionExpiration":{"NoncurrentDays":30}}]}' >/dev/null

echo "== logs"
$AWS logs create-log-group --log-group-name $LOGS 2>/dev/null || true
$AWS logs put-retention-policy --log-group-name $LOGS --retention-in-days 90

echo "== roles"
CREATED=
role $EXEC_ROLE ecs-tasks.amazonaws.com
$AWS iam attach-role-policy --role-name $EXEC_ROLE --policy-arn arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy
role $TASK_ROLE ecs-tasks.amazonaws.com
$AWS iam put-role-policy --role-name $TASK_ROLE --policy-name daily --policy-document "$(jq -n --arg b $BUCKET --arg a $ACCT --arg r $REGION --arg p $APP_PREFIX '{Version:"2012-10-17",Statement:[
  {Effect:"Allow",Action:["s3:ListBucket"],Resource:"arn:aws:s3:::\($b)"},
  {Effect:"Allow",Action:["s3:GetObject","s3:PutObject"],Resource:"arn:aws:s3:::\($b)/state/*"},
  {Effect:"Allow",Action:["ssm:GetParameter"],Resource:"arn:aws:ssm:\($r):\($a):parameter\($p)/*"},
  {Effect:"Allow",Action:["cloudwatch:PutMetricData"],Resource:"*",Condition:{StringEquals:{"cloudwatch:namespace":"CoveragePolicyWatch"}}},
  {Effect:"Allow",Action:["kms:Decrypt"],Resource:"*",Condition:{StringEquals:{"kms:ViaService":"ssm.\($r).amazonaws.com"}}}]}')"
role $SCHED_ROLE scheduler.amazonaws.com
$AWS iam put-role-policy --role-name $SCHED_ROLE --policy-name run-task --policy-document "$(jq -n --arg a $ACCT --arg r $REGION --arg f $FAMILY --arg e $EXEC_ROLE --arg t $TASK_ROLE '{Version:"2012-10-17",Statement:[
  {Effect:"Allow",Action:["ecs:RunTask"],Resource:"arn:aws:ecs:\($r):\($a):task-definition/\($f):*"},
  {Effect:"Allow",Action:["iam:PassRole"],Resource:["arn:aws:iam::\($a):role/\($e)","arn:aws:iam::\($a):role/\($t)"]}]}')"
[[ -n "$CREATED" ]] && sleep 12   # new roles take a few seconds to be usable

echo "== cluster and task"
$AWS ecs describe-clusters --clusters $CLUSTER --query 'clusters[?status==`ACTIVE`].clusterName' --output text | grep -q $CLUSTER \
  || $AWS ecs create-cluster --cluster-name $CLUSTER >/dev/null
BOOT='set -e
apt-get update -qq
apt-get install -y -qq --no-install-recommends poppler-utils git ca-certificates curl openssl >/dev/null
pip install -q --root-user-action=ignore awscli
git clone -q --depth 1 https://github.com/'$REPO' /w
exec timeout 7200 sh /w/ops/daily.sh'
TASKDEF=$(jq -n --arg f $FAMILY --arg e "arn:aws:iam::${ACCT}:role/${EXEC_ROLE}" --arg t "arn:aws:iam::${ACCT}:role/${TASK_ROLE}" \
  --arg l $LOGS --arg r $REGION --arg b $BUCKET --arg p $APP_PREFIX --arg boot "$BOOT" '{
  family:$f, requiresCompatibilities:["FARGATE"], networkMode:"awsvpc", cpu:"512", memory:"1024",
  runtimePlatform:{cpuArchitecture:"ARM64",operatingSystemFamily:"LINUX"},
  executionRoleArn:$e, taskRoleArn:$t,
  containerDefinitions:[{name:"daily", image:"public.ecr.aws/docker/library/python:3.12-slim", essential:true,
    command:["sh","-c",$boot],
    environment:[{name:"STATE_BUCKET",value:$b},{name:"APP_ID_PARAM",value:"\($p)/id"},{name:"APP_KEY_PARAM",value:"\($p)/private-key"},{name:"AWS_DEFAULT_REGION",value:$r},{name:"PYTHONUNBUFFERED",value:"1"}],
    logConfiguration:{logDriver:"awslogs",options:{"awslogs-group":$l,"awslogs-region":$r,"awslogs-stream-prefix":"daily"}}}]}')
TASKDEF_ARN=$($AWS ecs register-task-definition --cli-input-json "$TASKDEF" --query taskDefinition.taskDefinitionArn --output text)
echo "task definition $TASKDEF_ARN"

echo "== network (default VPC, public subnets, outbound only)"
VPC=$($AWS ec2 describe-vpcs --filters Name=isDefault,Values=true --query 'Vpcs[0].VpcId' --output text)
SUBNETS=($($AWS ec2 describe-subnets --filters Name=vpc-id,Values=$VPC Name=default-for-az,Values=true --query 'Subnets[].SubnetId' --output text))
SG=$($AWS ec2 describe-security-groups --filters Name=vpc-id,Values=$VPC Name=group-name,Values=${NAME}-daily --query 'SecurityGroups[0].GroupId' --output text)
if [[ "$SG" == None ]]; then
  SG=$($AWS ec2 create-security-group --group-name ${NAME}-daily --description "daily read: outbound only" --vpc-id $VPC --query GroupId --output text)
fi
NETWORK=$(jq -n --arg sg $SG '{awsvpcConfiguration:{Subnets:$ARGS.positional,SecurityGroups:[$sg],AssignPublicIp:"ENABLED"}}' --args $SUBNETS)

echo "== schedule: 13:23 UTC every day"
TARGET=$(jq -n --arg c "arn:aws:ecs:${REGION}:${ACCT}:cluster/${CLUSTER}" --arg r "arn:aws:iam::${ACCT}:role/${SCHED_ROLE}" \
  --arg td "${TASKDEF_ARN%:*}" --argjson n "$NETWORK" '{Arn:$c,RoleArn:$r,RetryPolicy:{MaximumRetryAttempts:0},
  EcsParameters:{TaskDefinitionArn:$td,LaunchType:"FARGATE",TaskCount:1,NetworkConfiguration:$n}}')
if $AWS scheduler get-schedule --name $FAMILY >/dev/null 2>&1; then OP=update-schedule; else OP=create-schedule; fi
$AWS scheduler $OP --name $FAMILY --schedule-expression 'cron(23 13 * * ? *)' --schedule-expression-timezone UTC \
  --flexible-time-window Mode=OFF --target "$TARGET" --state ENABLED >/dev/null

if [[ -n "$ALERT_EMAIL" ]]; then
  echo "== failure alert to the alert address"
  TOPIC=$($AWS sns create-topic --name ${NAME}-daily-failed --query TopicArn --output text)
  $AWS sns set-topic-attributes --topic-arn $TOPIC --attribute-name Policy --attribute-value "$(jq -n --arg t $TOPIC --arg a $ACCT '{Version:"2012-10-17",Statement:[
    {Effect:"Allow",Principal:{Service:"events.amazonaws.com"},Action:"sns:Publish",Resource:$t,Condition:{StringEquals:{"AWS:SourceAccount":$a}}}]}')"
  $AWS sns list-subscriptions-by-topic --topic-arn $TOPIC --query 'Subscriptions[].Endpoint' --output text | grep -q "$ALERT_EMAIL" \
    || $AWS sns subscribe --topic-arn $TOPIC --protocol email --notification-endpoint "$ALERT_EMAIL" >/dev/null
  $AWS events put-rule --name ${NAME}-daily-failed --event-pattern "$(jq -n --arg c "arn:aws:ecs:${REGION}:${ACCT}:cluster/${CLUSTER}" '{source:["aws.ecs"],"detail-type":["ECS Task State Change"],
    detail:{clusterArn:[$c],lastStatus:["STOPPED"],containers:{exitCode:[{"anything-but":0}]}}}')" >/dev/null
  $AWS events put-targets --rule ${NAME}-daily-failed --targets "$(jq -n --arg t $TOPIC '[{Id:"email",Arn:$t,
    InputTransformer:{InputPathsMap:{reason:"$.detail.stoppedReason",code:"$.detail.containers[0].exitCode",task:"$.detail.taskArn"},
    InputTemplate:"\"The Coverage Policy Watch daily read failed (exit <code>, <reason>). Task: <task>. Read the log group /coveragepolicywatch/daily.\""}}]')" >/dev/null  # Heartbeat: alarm when no run has succeeded for 26 hours. This catches a
  # run that never started, hung, or was skipped, which the rule above cannot.
  $AWS cloudwatch put-metric-alarm --alarm-name ${NAME}-daily-missing \
    --alarm-description "No successful Coverage Policy Watch daily read for 26 hours. Check the schedule and the log group /coveragepolicywatch/daily." \
    --namespace CoveragePolicyWatch --metric-name DailyReadSucceeded --statistic Sum \
    --period 3600 --evaluation-periods 26 --datapoints-to-alarm 26 --threshold 1 \
    --comparison-operator LessThanThreshold --treat-missing-data breaching \
    --alarm-actions $TOPIC --ok-actions $TOPIC
fi

echo "== run once now:"
echo "$AWS ecs run-task --cluster $CLUSTER --task-definition $FAMILY --launch-type FARGATE --network-configuration '$NETWORK'"
