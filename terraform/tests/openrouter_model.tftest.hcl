# Terraform >= 1.7. No real credentials or Cloud Run resources are used.
mock_provider "google" {}

variables {
  project_id        = "example-model-test"
  image_tag         = "test"
  github_repository = "example/test"
}

run "default_model" {
  command = plan

  assert {
    condition = alltrue([
      for envs in [
        google_cloud_run_v2_service.web.template[0].containers[0].env,
        google_cloud_run_v2_job.sync.template[0].template[0].containers[0].env
      ] : [for e in envs : e.value if e.name == "OPENROUTER_MODEL"] == [""]
    ])
    error_message = "Both containers must delegate the default model to the application."
  }
}

run "custom_model" {
  command = plan

  variables {
    openrouter_model = "vendor/model"
  }

  assert {
    condition = alltrue([
      for envs in [
        google_cloud_run_v2_service.web.template[0].containers[0].env,
        google_cloud_run_v2_job.sync.template[0].template[0].containers[0].env
      ] : [for e in envs : e.value if e.name == "OPENROUTER_MODEL"] == ["vendor/model"]
    ])
    error_message = "Both containers must receive the configured model ID."
  }
}
