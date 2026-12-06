# Deploy the consent matcher to AWS Lambda and schedule it nightly at 2am Eastern.
# ALL DATA IS SYNTHETIC. Do not use real patient data.
#
# Put this file next to lambda_function.py, then run it (don't paste it):
#     .\deploy_to_aws.ps1
#
# Prereqs: AWS CLI logged in (aws configure), and your IAM user needs permission
# to manage IAM roles, Lambda, and EventBridge Scheduler (see instructions).

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot   # always run from this script's folder

# ---- Settings ---------------------------------------------------------------
$REGION     = "us-east-1"
$BUCKET     = "jared-fake-data"
$FUNC       = "consent-matcher"
$LAMBDA_ROLE = "consent-matcher-lambda-role"
$SCHED_ROLE  = "consent-matcher-scheduler-role"
$SCHEDULE   = "consent-matcher-nightly"
$CRON       = "cron(0 2 * * ? *)"          # 2:00 AM every day
$TIMEZONE   = "America/New_York"           # handles daylight saving automatically

function Check($step) {
    if ($LASTEXITCODE -ne 0) { throw "Step failed: $step. Fix the error above and re-run." }
    Write-Host "OK: $step" -ForegroundColor Green
}

$ACCOUNT = aws sts get-caller-identity --query Account --output text;   Check "Logged in (account $ACCOUNT)"

# ---- 1. Role the Lambda runs as: write logs + read/write ONLY this bucket ----
Set-Content -Encoding ascii lambda-trust.json '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
Set-Content -Encoding ascii lambda-s3.json ('{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":["s3:GetObject","s3:PutObject"],"Resource":"arn:aws:s3:::' + $BUCKET + '/*"}]}')

aws iam create-role --role-name $LAMBDA_ROLE --assume-role-policy-document file://lambda-trust.json | Out-Null;  Check "Lambda role"
aws iam attach-role-policy --role-name $LAMBDA_ROLE --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole;  Check "Logging permission"
aws iam put-role-policy --role-name $LAMBDA_ROLE --policy-name s3-access --policy-document file://lambda-s3.json;  Check "S3 permission"

Write-Host "Waiting 15s for the new role to be ready..." ; Start-Sleep -Seconds 15

# ---- 2. Package + create the function ---------------------------------------
Compress-Archive -Path lambda_function.py -DestinationPath function.zip -Force;  Check "Zipped code"

aws lambda create-function --region $REGION --function-name $FUNC `
    --runtime python3.13 --handler lambda_function.lambda_handler `
    --role "arn:aws:iam::${ACCOUNT}:role/$LAMBDA_ROLE" `
    --zip-file fileb://function.zip --timeout 60 --memory-size 256 `
    --environment "Variables={BUCKET=$BUCKET}" | Out-Null;  Check "Lambda function"

aws lambda wait function-active-v2 --region $REGION --function-name $FUNC;  Check "Function active"

# ---- 3. Role the scheduler uses to start the function -----------------------
$FUNC_ARN = "arn:aws:lambda:${REGION}:${ACCOUNT}:function:$FUNC"
Set-Content -Encoding ascii sched-trust.json '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"scheduler.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
Set-Content -Encoding ascii sched-invoke.json ('{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":"lambda:InvokeFunction","Resource":"' + $FUNC_ARN + '"}]}')

aws iam create-role --role-name $SCHED_ROLE --assume-role-policy-document file://sched-trust.json | Out-Null;  Check "Scheduler role"
aws iam put-role-policy --role-name $SCHED_ROLE --policy-name invoke-matcher --policy-document file://sched-invoke.json;  Check "Invoke permission"

Write-Host "Waiting 15s for the new role to be ready..." ; Start-Sleep -Seconds 15

# ---- 4. Nightly schedule ----------------------------------------------------
Set-Content -Encoding ascii sched-target.json ('{"Arn":"' + $FUNC_ARN + '","RoleArn":"arn:aws:iam::' + $ACCOUNT + ':role/' + $SCHED_ROLE + '"}')

aws scheduler create-schedule --region $REGION --name $SCHEDULE `
    --schedule-expression $CRON --schedule-expression-timezone $TIMEZONE `
    --flexible-time-window Mode=OFF --target file://sched-target.json | Out-Null;  Check "Nightly schedule"

# ---- 5. Test it right now (don't wait until 2am) ----------------------------
aws lambda invoke --region $REGION --function-name $FUNC test-result.json | Out-Null;  Check "Test run"
Write-Host ""
Write-Host "Test run result:" -ForegroundColor Cyan
Get-Content test-result.json

# tidy up temp files
Remove-Item lambda-trust.json, lambda-s3.json, sched-trust.json, sched-invoke.json, sched-target.json, function.zip -ErrorAction SilentlyContinue

Write-Host ""
Write-Host "Done. '$FUNC' runs every night at 2:00 AM Eastern." -ForegroundColor Cyan
