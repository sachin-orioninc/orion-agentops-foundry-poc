$subscriptionId = "53b45952-0bb8-4260-9e1f-1df1718edeb9"
$repo           = "sachin-orioninc/orion-agentops-foundry-poc"
$foundryName    = "test-foundry-resource1411"
$appName        = "orion-agentops-foundry-poc"
$roleName       = "Foundry User"

az account set --subscription $subscriptionId
$tenantId = az account show --query tenantId -o tsv

$appId = az ad app list --display-name $appName --query "[0].appId" -o tsv
if (-not $appId) {
  $appId = az ad app create --display-name $appName --query appId -o tsv
  Write-Host "Created app registration $appId"
} else {
  Write-Host "Using existing app registration $appId"
}

$spId = az ad sp list --filter "appId eq '$appId'" --query "[0].id" -o tsv
if (-not $spId) {
  $spId = az ad sp create --id $appId --query id -o tsv
  Write-Host "Created service principal $spId"
}

$existing = @(az ad app federated-credential list --id $appId --query "[].name" -o tsv)
$credentials = @(
  @{ name = "github-pull-request"; subject = "repo:${repo}:pull_request" },
  @{ name = "github-main-branch";  subject = "repo:${repo}:ref:refs/heads/main" }
)
foreach ($c in $credentials) {
  if ($existing -contains $c.name) {
    Write-Host "Federated credential $($c.name) already exists, skipping"
    continue
  }
  $file = New-TemporaryFile
  @{
    name      = $c.name
    issuer    = "https://token.actions.githubusercontent.com"
    subject   = $c.subject
    audiences = @("api://AzureADTokenExchange")
  } | ConvertTo-Json | Set-Content -Path $file -Encoding utf8
  az ad app federated-credential create --id $appId --parameters "@$($file.FullName)" | Out-Null
  Remove-Item $file
  Write-Host "Created federated credential $($c.name)"
}

$scope = az resource list --name $foundryName --query "[0].id" -o tsv
if (-not $scope) { throw "Foundry resource '$foundryName' not found in this subscription" }

$hasRole = az role assignment list --assignee-object-id $spId --role $roleName --scope $scope --query "[0].id" -o tsv
if (-not $hasRole) {
  az role assignment create --assignee-object-id $spId --assignee-principal-type ServicePrincipal --role $roleName --scope $scope | Out-Null
  Write-Host "Assigned role '$roleName'"
} else {
  Write-Host "Role '$roleName' already assigned, skipping"
}

Write-Host ""
Write-Host "AZURE_CLIENT_ID       = $appId"
Write-Host "AZURE_TENANT_ID       = $tenantId"
Write-Host "AZURE_SUBSCRIPTION_ID = $subscriptionId"