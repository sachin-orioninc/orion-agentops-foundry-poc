$subscriptionId = "53b45952-0bb8-4260-9e1f-1df1718edeb9"
$repo           = "sachin-orioninc/orion-agentops-foundry-poc"
$foundryName    = "test-foundry-resource1411"
$appName        = "orion-agentops-foundry-poc"

az account set --subscription $subscriptionId
$tenantId = az account show --query tenantId -o tsv

$appId = az ad app create --display-name $appName --query appId -o tsv
az ad sp create --id $appId | Out-Null

$credentials = @(
  @{ name = "github-pull-request"; subject = "repo:${repo}:pull_request" },
  @{ name = "github-main-branch";  subject = "repo:${repo}:ref:refs/heads/main" }
)
foreach ($c in $credentials) {
  $file = New-TemporaryFile
  @{
    name      = $c.name
    issuer    = "https://token.actions.githubusercontent.com"
    subject   = $c.subject
    audiences = @("api://AzureADTokenExchange")
  } | ConvertTo-Json | Set-Content -Path $file -Encoding utf8
  az ad app federated-credential create --id $appId --parameters "@$($file.FullName)" | Out-Null
  Remove-Item $file
}

$scope = az resource list --name $foundryName --query "[0].id" -o tsv
az role assignment create --assignee $appId --role "Azure AI User" --scope $scope | Out-Null

Write-Host "AZURE_CLIENT_ID       = $appId"
Write-Host "AZURE_TENANT_ID       = $tenantId"
Write-Host "AZURE_SUBSCRIPTION_ID = $subscriptionId"