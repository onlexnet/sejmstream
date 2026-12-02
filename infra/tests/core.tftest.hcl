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
}

mock_provider "azapi" {
  override_during = plan

  mock_resource "azapi_resource" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/test/providers/Microsoft.DurableTask/schedulers/test"
      output = {
        properties = {
          endpoint = "https://scheduler.example.test"
        }
      }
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
}

override_resource {
  target          = azurerm_storage_account.function_app
  override_during = plan
  values = {
    id                        = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/test/providers/Microsoft.Storage/storageAccounts/function"
    primary_connection_string = "host-storage"
  }
}

override_resource {
  target          = azurerm_storage_account.domain_storage
  override_during = plan
  values = {
    id                        = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/test/providers/Microsoft.Storage/storageAccounts/domain"
    primary_connection_string = "domain-storage"
    primary_queue_endpoint    = "https://domain.queue.core.windows.net/"
  }
}

override_resource {
  target          = azurerm_function_app_flex_consumption.main
  override_during = plan
  values = {
    id = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/test/providers/Microsoft.Web/sites/function"
    identity = {
      principal_id = "00000000-0000-0000-0000-000000000005"
      tenant_id    = "00000000-0000-0000-0000-000000000003"
    }
  }
}

override_resource {
  target          = azurerm_log_analytics_workspace.main
  override_during = plan
  values = {
    id = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test"
  }
}

override_resource {
  target          = azurerm_key_vault_secret.telegram_bot_token[0]
  override_during = plan
  values = {
    versionless_id = "https://vault.example.test/secrets/telegram-bot-token"
  }
}

override_resource {
  target          = azurerm_key_vault_secret.spring_datasource_password[0]
  override_during = plan
  values = {
    versionless_id = "https://vault.example.test/secrets/spring-datasource-password"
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

run "core_runtime_contract" {
  command = plan

  # The root also imports a live Key Vault policy, which cannot be mocked.
  plan_options {
    target = [
      azurerm_function_app_flex_consumption.main,
      azurerm_role_assignment.function_storage_blob_data_contributor,
      azurerm_role_assignment.function_storage_queue_data_contributor,
      azurerm_role_assignment.function_storage_table_data_contributor,
      azurerm_role_assignment.domain_storage_queue_data_contributor,
      azurerm_role_assignment.function_durable_task_data_contributor,
      azurerm_key_vault_access_policy.function_app,
      azurerm_monitor_diagnostic_setting.function_app,
      github_actions_environment_secret.azure,
    ]
  }

  variables {
    github_environments = {
      prod    = {}
      staging = {}
    }
  }

  assert {
    condition = (
      azurerm_service_plan.function_app.sku_name == "FC1" &&
      azurerm_function_app_flex_consumption.main.runtime_name == "java" &&
      azurerm_function_app_flex_consumption.main.runtime_version == "25" &&
      azurerm_function_app_flex_consumption.main.https_only &&
      azurerm_function_app_flex_consumption.main.identity[0].type == "SystemAssigned" &&
      azurerm_function_app_flex_consumption.main.storage_authentication_type == "StorageAccountConnectionString"
    )
    error_message = "The Function App must retain its Flex Consumption runtime, identity and storage authentication."
  }

  assert {
    condition = (
      azurerm_function_app_flex_consumption.main.app_settings["AzureWebJobsStorage"] == azurerm_storage_account.function_app.primary_connection_string &&
      azurerm_function_app_flex_consumption.main.app_settings["DomainStorage"] == azurerm_storage_account.domain_storage.primary_connection_string &&
      azurerm_storage_account.function_app.name != azurerm_storage_account.domain_storage.name &&
      azurerm_storage_account.function_app.min_tls_version == "TLS1_2" &&
      azurerm_storage_account.domain_storage.min_tls_version == "TLS1_2" &&
      azurerm_function_app_flex_consumption.main.app_settings["INTERPELLATION_PUBLISH_QUEUE_NAME"] == azurerm_storage_queue.interpellation_publish.name &&
      azurerm_function_app_flex_consumption.main.app_settings["INTERPELLATION_PUBLISH_DEAD_LETTER_QUEUE_NAME"] == azurerm_storage_queue.interpellation_publish_dead_letter.name &&
      azurerm_function_app_flex_consumption.main.app_settings["COLLECT_ORCHESTRATOR_QUEUE_NAME"] == azurerm_storage_queue.collect_orchestrator.name &&
      output.collect_orchestrator_queue_url == "https://domain.queue.core.windows.net/${azurerm_storage_queue.collect_orchestrator.name}"
    )
    error_message = "The Function App must use separate host and domain storage and the provisioned queues."
  }

  assert {
    condition = (
      azurerm_function_app_flex_consumption.main.app_settings["TASKHUB_NAME"] == azapi_resource.durable_task_scheduler_task_hub.name &&
      azurerm_function_app_flex_consumption.main.app_settings["DURABLE_TASK_SCHEDULER_CONNECTION_STRING"] == "Endpoint=https://scheduler.example.test;Authentication=ManagedIdentity" &&
      azurerm_role_assignment.function_durable_task_data_contributor.scope == azapi_resource.durable_task_scheduler_task_hub.id &&
      azurerm_role_assignment.function_durable_task_data_contributor.role_definition_name == "Durable Task Data Contributor"
    )
    error_message = "The Function App must connect to the configured task hub with managed identity."
  }

  assert {
    condition = (
      azurerm_role_assignment.function_storage_blob_data_contributor.scope == azurerm_storage_account.function_app.id &&
      azurerm_role_assignment.function_storage_blob_data_contributor.role_definition_name == "Storage Blob Data Contributor" &&
      azurerm_role_assignment.function_storage_blob_data_contributor.principal_id == azurerm_function_app_flex_consumption.main.identity[0].principal_id &&
      azurerm_role_assignment.function_storage_queue_data_contributor.scope == azurerm_storage_account.function_app.id &&
      azurerm_role_assignment.function_storage_queue_data_contributor.role_definition_name == "Storage Queue Data Contributor" &&
      azurerm_role_assignment.function_storage_queue_data_contributor.principal_id == azurerm_function_app_flex_consumption.main.identity[0].principal_id &&
      azurerm_role_assignment.function_storage_table_data_contributor.scope == azurerm_storage_account.function_app.id &&
      azurerm_role_assignment.function_storage_table_data_contributor.role_definition_name == "Storage Table Data Contributor" &&
      azurerm_role_assignment.function_storage_table_data_contributor.principal_id == azurerm_function_app_flex_consumption.main.identity[0].principal_id &&
      azurerm_role_assignment.domain_storage_queue_data_contributor.scope == azurerm_storage_account.domain_storage.id &&
      azurerm_role_assignment.domain_storage_queue_data_contributor.role_definition_name == "Storage Queue Data Contributor" &&
      azurerm_role_assignment.domain_storage_queue_data_contributor.principal_id == azurerm_function_app_flex_consumption.main.identity[0].principal_id
    )
    error_message = "The Function App must retain its storage data-plane permissions."
  }

  assert {
    condition = (
      azurerm_key_vault.main.purge_protection_enabled &&
      azurerm_key_vault_access_policy.function_app.object_id == azurerm_function_app_flex_consumption.main.identity[0].principal_id &&
      contains(azurerm_key_vault_access_policy.function_app.secret_permissions, "Get") &&
      azurerm_function_app_flex_consumption.main.app_settings["TELEGRAM_BOT_TOKEN"] == "@Microsoft.KeyVault(SecretUri=${azurerm_key_vault_secret.telegram_bot_token[0].versionless_id})" &&
      azurerm_function_app_flex_consumption.main.app_settings["DB_PASSWORD"] == "@Microsoft.KeyVault(SecretUri=${azurerm_key_vault_secret.spring_datasource_password[0].versionless_id})"
    )
    error_message = "The Function App must retain Key Vault secret references and read access."
  }

  assert {
    condition = (
      length(github_actions_environment_secret.azure) == 8 &&
      github_actions_environment_secret.azure["prod:AZURE_FUNCTIONAPP_NAME"].value == azurerm_function_app_flex_consumption.main.name &&
      github_actions_environment_secret.azure["staging:AZURE_FUNCTIONAPP_NAME"].value == azurerm_function_app_flex_consumption.main.name &&
      azurerm_monitor_diagnostic_setting.function_app.target_resource_id == azurerm_function_app_flex_consumption.main.id &&
      azurerm_monitor_diagnostic_setting.function_app.log_analytics_workspace_id == azurerm_log_analytics_workspace.main.id
    )
    error_message = "Each GitHub environment must receive deployment secrets and Function diagnostics must be connected."
  }
}

run "rejects_invalid_runtime_inputs" {
  command = plan

  plan_options {
    target = [azurerm_function_app_flex_consumption.main]
  }

  variables {
    function_durable_hub_name         = "invalid-hub"
    telegram_allowed_chat_id          = "not-a-number"
    interpellation_publish_queue_name = "INVALID"
  }

  expect_failures = [
    var.function_durable_hub_name,
    var.telegram_allowed_chat_id,
    var.interpellation_publish_queue_name,
  ]
}
