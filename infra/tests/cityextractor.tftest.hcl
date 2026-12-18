mock_provider "azurerm" {
  override_during = plan

  mock_data "azurerm_client_config" {
    defaults = {
      client_id       = "00000000-0000-0000-0000-000000000001"
      object_id       = "00000000-0000-0000-0000-000000000002"
      tenant_id       = "00000000-0000-0000-0000-000000000003"
      subscription_id = "00000000-0000-0000-0000-000000000004"
    }
  }

  mock_resource "azurerm_storage_account" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/test/providers/Microsoft.Storage/storageAccounts/sejmstrdevcxabcde"
    }
  }

  mock_resource "azurerm_function_app_flex_consumption" {
    defaults = {
      id               = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/test/providers/Microsoft.Web/sites/sejmstr-dev-cityx-abcde"
      default_hostname = "sejmstr-dev-cityx-abcde.azurewebsites.net"
      identity = {
        principal_id = "00000000-0000-0000-0000-0000000000c1"
        tenant_id    = "00000000-0000-0000-0000-000000000003"
      }
    }
  }
}

mock_provider "azapi" {
  override_during = plan

  mock_resource "azapi_resource" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/test/providers/Microsoft.CognitiveServices/accounts/sejmstr-dev-agents-abcde"
    }
  }
}

mock_provider "github" {
  override_during = plan
}

mock_provider "random" {
  override_during = plan

  mock_resource "random_string" {
    defaults = {
      result = "abcde"
      id     = "abcde"
    }
  }

  mock_resource "random_password" {
    defaults = {
      result = "testfunctionkey"
    }
  }
}

variables {
  telegram_bot_token         = "test-token"
  telegram_allowed_chat_id   = "123"
  facebook_token             = "test-token"
  spring_datasource_url      = "jdbc:postgresql://localhost/test"
  spring_datasource_username = "test"
  spring_datasource_password = "test-password"
  github_app_id              = "1"
  github_app_installation_id = "1"
  github_app_pem             = "test-pem"
}

run "provisions_python_flex_app_with_keyless_model_access" {
  command = plan

  # Exclude the shared root's live Key Vault import from these mocked feature plans.
  plan_options {
    target = [
      azurerm_function_app_flex_consumption.cityextractor,
      azurerm_role_assignment.cityextractor_openai_user,
      azurerm_role_assignment.cityextractor_storage_blob_data_contributor,
      azurerm_role_assignment.cityextractor_deployment_storage_blob_data_contributor,
      azurerm_role_assignment.cityextractor_storage_queue_data_contributor,
      azurerm_role_assignment.cityextractor_storage_table_data_contributor,
      azurerm_key_vault_secret.cityextractor_function_key,
      azapi_resource_action.cityextractor_function_key,
      github_actions_environment_secret.cityextractor,
      github_actions_environment_variable.cityextractor,
    ]
  }

  assert {
    condition = (
      azurerm_function_app_flex_consumption.cityextractor.runtime_name == "python" &&
      azurerm_function_app_flex_consumption.cityextractor.runtime_version == "3.13" &&
      azurerm_function_app_flex_consumption.cityextractor.https_only &&
      azurerm_service_plan.cityextractor.sku_name == "FC1" &&
      azurerm_service_plan.cityextractor.name == "sejmstr-dev-cityx-plan-flex"
    )
    error_message = "The City extractor must be an HTTPS-only Python 3.13 Flex app with a system identity on its own FC1 plan."
  }

  assert {
    condition     = azurerm_function_app_flex_consumption.cityextractor.maximum_instance_count == 10
    error_message = "The instance cap must default to 10 to bound concurrent billable inference."
  }

  assert {
    condition = (
      azurerm_role_assignment.cityextractor_openai_user.scope == azapi_resource.foundry_agent_account.id &&
      azurerm_role_assignment.cityextractor_openai_user.role_definition_name == "Cognitive Services OpenAI User" &&
      azurerm_role_assignment.cityextractor_openai_user.principal_id == azurerm_function_app_flex_consumption.cityextractor.identity[0].principal_id
    )
    error_message = "The app identity must get Cognitive Services OpenAI User on the foundry_agent account, not the key-based location account."
  }

  assert {
    condition = (
      azurerm_function_app_flex_consumption.cityextractor.app_settings["CITY_MODEL_ENDPOINT"] == "https://sejmstr-dev-agents-abcde.openai.azure.com/openai/v1/" &&
      azurerm_function_app_flex_consumption.cityextractor.app_settings["CITY_MODEL_DEPLOYMENT"] == azurerm_cognitive_deployment.foundry_agent.name &&
      azurerm_function_app_flex_consumption.cityextractor.app_settings["CITY_MODEL_CREDENTIAL"] == "managed_identity" &&
      azurerm_function_app_flex_consumption.cityextractor.app_settings["CITY_REGISTRY_PATH"] == "registry/teryt.sqlite" &&
      length([
        for name in keys(azurerm_function_app_flex_consumption.cityextractor.app_settings) : name
        if can(regex("KEY|FOUNDRY_LOCATION|OPENAI_API", upper(name)))
      ]) == 0
    )
    error_message = "Model settings must target the Entra-only foundry_agent deployment with managed identity and contain no key-based model settings."
  }

  assert {
    condition = (
      azurerm_storage_account.cityextractor.name == "sejmstrdevcxabcde" &&
      azurerm_role_assignment.cityextractor_storage_blob_data_contributor.scope == azurerm_storage_account.cityextractor.id &&
      azurerm_role_assignment.cityextractor_deployment_storage_blob_data_contributor.principal_id == data.azurerm_client_config.current.object_id
    )
    error_message = "The app must use dedicated host storage with the same role assignments as fun_sejmlive."
  }

  assert {
    condition = (
      azurerm_key_vault_secret.cityextractor_function_key.name == "cityextractor-function-key" &&
      azapi_resource_action.cityextractor_function_key.resource_id == azurerm_function_app_flex_consumption.cityextractor.id &&
      azapi_resource_action.cityextractor_function_key.action == "host/default/functionKeys/default-client" &&
      azapi_resource_action.cityextractor_function_key.method == "PUT"
    )
    error_message = "The generated function key must be stored in Key Vault and registered as the host key default-client."
  }

  assert {
    condition = (
      length(github_actions_environment_secret.cityextractor) == 1 &&
      github_actions_environment_secret.cityextractor["prod:CITYEXTRACTOR_FUNCTIONAPP_NAME"].value == "sejmstr-dev-cityx-abcde" &&
      github_actions_environment_variable.cityextractor["prod:CITYEXTRACTOR_HOSTNAME"].value == "sejmstr-dev-cityx-abcde.azurewebsites.net"
    )
    error_message = "The prod environment must receive the app name as a secret and its hostname as a variable."
  }

  assert {
    condition = (
      output.cityextractor_function_app_name == "sejmstr-dev-cityx-abcde" &&
      output.cityextractor_function_app_hostname == "sejmstr-dev-cityx-abcde.azurewebsites.net" &&
      output.cityextractor_function_app_principal_id == "00000000-0000-0000-0000-0000000000c1"
    )
    error_message = "Outputs must expose the app name, hostname and principal ID."
  }
}

run "instance_cap_is_configurable" {
  command = plan

  plan_options {
    target = [azurerm_function_app_flex_consumption.cityextractor]
  }

  variables {
    cityextractor_maximum_instance_count = 3
  }

  assert {
    condition     = azurerm_function_app_flex_consumption.cityextractor.maximum_instance_count == 3
    error_message = "The instance cap must follow cityextractor_maximum_instance_count."
  }
}
