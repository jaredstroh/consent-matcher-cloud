# Deploy the consent matcher Azure Function to a real Azure account.
# ALL DATA IS SYNTHETIC (fake_*.csv). Do not use real patient data.
#
# Run from your "Azure Project - Consents" folder:
#     .\deploy_to_azure.ps1
#
# Prereqs: Azure account, Azure CLI (az), Functions Core Tools (func), and
# the consent-matcher-func folder + fake CSVs in this folder.

$ErrorActionPreference = "Stop"

# ---- Names: storage + app names must be unique across ALL of Azure --------
$RG       = "rg-consent-matcher"
$LOCATION = "eastus"
$STORAGE  = "jaredconsentdata"        # 3-24 lowercase letters/numbers only
$APP      = "jared-consent-matcher"   # becomes jared-consent-matcher.azurewebsites.net
$SCHEDULE = "0 0 7 * * *"             # daily 07:00 UTC = 2am Eastern (winter)

function Check($step) {
    if ($LASTEXITCODE -ne 0) { throw "Step failed: $step. Fix the error above and re-run." }
    Write-Host "OK: $step" -ForegroundColor Green
}

# 1. Log in (opens a browser)
az login | Out-Null;                                                    Check "Logged in"

# 2. Make sure the services we need are enabled on a new subscription
az provider register --namespace Microsoft.Web --wait;                  Check "Web provider"
az provider register --namespace Microsoft.Storage --wait;              Check "Storage provider"
az provider register --namespace Microsoft.Insights --wait;             Check "Insights provider"

# 3. Resource group = a folder that holds everything for this project
az group create -n $RG -l $LOCATION | Out-Null;                         Check "Resource group"

# 4. Storage account (private) for the data + the function's own bookkeeping
az storage account create -n $STORAGE -g $RG -l $LOCATION --sku Standard_LRS `
    --allow-blob-public-access false | Out-Null;                        Check "Storage account"

$CONN = az storage account show-connection-string -n $STORAGE -g $RG `
    --query connectionString -o tsv;                                    Check "Got connection string"

# 5. Upload the fake data
az storage container create -n fake-data --connection-string $CONN | Out-Null;  Check "Container"
az storage blob upload-batch -d fake-data -s . --pattern "fake_*.csv" `
    --connection-string $CONN --overwrite | Out-Null;                   Check "Uploaded fake CSVs"

# 6. Function App on the Flex Consumption (pay-per-use) plan, Python 3.13
az functionapp create -g $RG -n $APP --storage-account $STORAGE `
    --flexconsumption-location $LOCATION --runtime python `
    --runtime-version 3.13 | Out-Null;                                  Check "Function App"

# 7. Settings: nightly schedule + where the data lives
az functionapp config appsettings set -g $RG -n $APP --settings `
    "MATCHER_SCHEDULE=$SCHEDULE" "DATA_CONNECTION_STRING=$CONN" | Out-Null;  Check "App settings"

# 8. Publish the code (Azure installs requirements.txt for you)
Push-Location consent-matcher-func
func azure functionapp publish $APP --python
$code = $LASTEXITCODE
Pop-Location
if ($code -ne 0) { throw "Publish failed - see error above." }
Write-Host "OK: Code published" -ForegroundColor Green

Write-Host ""
Write-Host "Done. '$APP' will run the matcher daily on schedule '$SCHEDULE' (UTC)." -ForegroundColor Cyan
Write-Host "To delete EVERYTHING later:  az group delete -n $RG --yes" -ForegroundColor Yellow