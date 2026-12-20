# City extractor HTTP service (fun_cityextractor/): a Python Flex Consumption Function App that
# calls the Entra-only foundry_agent model account with its own managed identity.
# Every extract call is billable inference; maximum_instance_count caps concurrent spend.

variable "cityextractor_maximum_instance_count" {
  description = "Upper bound on City extractor Function App instances; caps concurrent billable inference."
  type        = number
  default     = 10
}

locals {
  cityextractor_service_plan_name    = "${local.resource_prefix}-cityx-plan-flex"
  cityextractor_storage_account_name = "${local.name_prefix}${local.environment}cx${local.global_suffix}"
  cityextractor_app_name             = "${local.resource_prefix}-cityx-${local.global_suffix}"
  cityextractor_function_key_name    = "default-client"

  cityextractor_github_secrets = {
    CITYEXTRACTOR_FUNCTIONAPP_NAME = azurerm_function_app_flex_consumption.cityextractor.name
  }
  cityextractor_github_variables = {
    CITYEXTRACTOR_HOSTNAME = azurerm_function_app_flex_consumption.cityextractor.default_hostname
  }
}

# A Flex Consumption (FC1) plan hosts exactly one app, so the service gets its own plan.
resource "azurerm_service_plan" "cityextractor" {
  name                = local.cityextractor_service_plan_name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  os_type             = "Linux"
  sku_name            = "FC1"
  tags                = local.common_tags
}

# Dedicated host storage: Functions host IDs are truncated to 32 characters, and two apps with
# similar long names sharing host storage can collide.
resource "azurerm_storage_account" "cityextractor" {
  name                     = local.cityextractor_storage_account_name
  resource_group_name      = azurerm_resource_group.main.name
  location                 = azurerm_resource_group.main.location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  min_tls_version          = "TLS1_2"
  tags                     = local.common_tags
}

resource "azurerm_storage_container" "cityextractor_deployment" {
  name                  = "function-deploy"
  storage_account_id    = azurerm_storage_account.cityextractor.id
  container_access_type = "private"
}

resource "azurerm_function_app_flex_consumption" "cityextractor" {
  name                = local.cityextractor_app_name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name

  service_plan_id = azurerm_service_plan.cityextractor.id

  storage_container_type     = "blobContainer"
  storage_container_endpoint = "${azurerm_storage_account.cityextractor.primary_blob_endpoint}${azurerm_storage_container.cityextractor_deployment.name}"
  # TODO: Switch to SystemAssignedIdentity together with azurerm_function_app_flex_consumption.main
  # once Kudu on Flex Consumption can obtain an MSI token (see the note in main.tf).
  storage_authentication_type = "StorageAccountConnectionString"
  storage_access_key          = azurerm_storage_account.cityextractor.primary_access_key

  runtime_name           = "python"
  runtime_version        = "3.13"
  maximum_instance_count = var.cityextractor_maximum_instance_count
  instance_memory_in_mb  = 2048

  https_only = true

  identity {
    type = "SystemAssigned"
  }

  site_config {}

  app_settings = {
    # Host storage only (bookkeeping, keys and deployment artifacts); see storage_access_key above.
    AzureWebJobsStorage                   = azurerm_storage_account.cityextractor.primary_connection_string
    APPLICATIONINSIGHTS_CONNECTION_STRING = azurerm_application_insights.main[0].connection_string
    CITY_MODEL_ENDPOINT                   = local.foundry_agent_github_variables.CITY_MODEL_ENDPOINT
    CITY_MODEL_DEPLOYMENT                 = azurerm_cognitive_deployment.foundry_agent.name
    CITY_MODEL_CREDENTIAL                 = "managed_identity"
    CITY_REGISTRY_PATH                    = "registry/teryt.sqlite"
  }

  tags = local.common_tags
}

resource "azurerm_role_assignment" "cityextractor_storage_blob_data_contributor" {
  scope                = azurerm_storage_account.cityextractor.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_function_app_flex_consumption.cityextractor.identity[0].principal_id
}

resource "azurerm_role_assignment" "cityextractor_deployment_storage_blob_data_contributor" {
  scope                = azurerm_storage_account.cityextractor.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "azurerm_role_assignment" "cityextractor_storage_queue_data_contributor" {
  scope                = azurerm_storage_account.cityextractor.id
  role_definition_name = "Storage Queue Data Contributor"
  principal_id         = azurerm_function_app_flex_consumption.cityextractor.identity[0].principal_id
}

resource "azurerm_role_assignment" "cityextractor_storage_table_data_contributor" {
  scope                = azurerm_storage_account.cityextractor.id
  role_definition_name = "Storage Table Data Contributor"
  principal_id         = azurerm_function_app_flex_consumption.cityextractor.identity[0].principal_id
}

# Keyless model access: the app's identity on the Entra-only foundry_agent account. Deliberately
# not foundry_location, which is key-based and serves fun_sejmlive's adapter.
resource "azurerm_role_assignment" "cityextractor_openai_user" {
  scope                = azapi_resource.foundry_agent_account.id
  role_definition_name = "Cognitive Services OpenAI User"
  principal_id         = azurerm_function_app_flex_consumption.cityextractor.identity[0].principal_id
}

# Function key: Terraform owns the value, registers it as the host key "default-client" and keeps
# a copy in Key Vault for callers. Rotate by replacing random_password.cityextractor_function_key.
resource "random_password" "cityextractor_function_key" {
  length  = 48
  special = false
}

resource "azurerm_key_vault_secret" "cityextractor_function_key" {
  name         = "cityextractor-function-key"
  value        = random_password.cityextractor_function_key.result
  key_vault_id = azurerm_key_vault.main.id

  depends_on = [azurerm_key_vault_access_policy.deployer]
}

resource "azapi_resource_action" "cityextractor_function_key" {
  type        = "Microsoft.Web/sites@2024-04-01"
  resource_id = azurerm_function_app_flex_consumption.cityextractor.id
  action      = "host/default/functionKeys/${local.cityextractor_function_key_name}"
  method      = "PUT"

  body = {
    properties = {
      name  = local.cityextractor_function_key_name
      value = random_password.cityextractor_function_key.result
    }
  }

  # Re-register the key whenever its value changes.
  lifecycle {
    replace_triggered_by = [random_password.cityextractor_function_key]
  }

  # The Functions host must be up to accept the key; a racing first apply converges on re-apply.
  depends_on = [azurerm_function_app_flex_consumption.cityextractor]
}

resource "github_actions_environment_secret" "cityextractor" {
  for_each = {
    for entry in flatten([
      for environment, _ in var.github_environments : [
        for name, value in local.cityextractor_github_secrets : {
          key = "${environment}:${name}", environment = environment, name = name, value = value
        }
      ]
    ]) : entry.key => entry
  }

  repository  = var.github_repo
  environment = github_repository_environment.deployment[each.value.environment].environment
  secret_name = each.value.name
  value       = each.value.value
}

resource "github_actions_environment_variable" "cityextractor" {
  for_each = {
    for entry in flatten([
      for environment, _ in var.github_environments : [
        for name, value in local.cityextractor_github_variables : {
          key = "${environment}:${name}", environment = environment, name = name, value = value
        }
      ]
    ]) : entry.key => entry
  }

  repository    = var.github_repo
  environment   = github_repository_environment.deployment[each.value.environment].environment
  variable_name = each.value.name
  value         = each.value.value
}

output "cityextractor_function_app_name" {
  value = azurerm_function_app_flex_consumption.cityextractor.name
}

output "cityextractor_function_app_hostname" {
  value = azurerm_function_app_flex_consumption.cityextractor.default_hostname
}

output "cityextractor_function_app_principal_id" {
  value = azurerm_function_app_flex_consumption.cityextractor.identity[0].principal_id
}

output "cityextractor_function_key_secret_versionless_id" {
  value = azurerm_key_vault_secret.cityextractor_function_key.versionless_id
}
