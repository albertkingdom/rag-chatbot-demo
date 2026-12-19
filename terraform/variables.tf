variable "project_id" {
  description = "GCP project ID where all resources are created."
  type        = string
}

variable "region" {
  description = "GCP region for Cloud Run, Artifact Registry, and the shared bucket."
  type        = string
  default     = "asia-east1"
}

variable "image_tag" {
  description = "Container image tag (git SHA) to deploy to the Service and Job."
  type        = string
}

variable "openrouter_model" {
  description = "Shared OpenRouter model ID for web and sync. Leave blank to use the application default."
  type        = string
  default     = ""
  nullable    = false
}

variable "github_repository" {
  description = "GitHub repo allowed to authenticate via WIF, in 'owner/repo' form."
  type        = string
}

variable "rate_limit_rpm" {
  description = "Per-API-key request rate limit (requests per minute) injected into the Service."
  type        = number
  default     = 60
}

variable "guardrail_allowed_email_domains" {
  description = "Comma-separated email domains the output guardrail lets through; empty string blocks every address."
  type        = string
  default     = "example.com"
}

variable "session_ttl_seconds" {
  description = "TTL in seconds for Redis-backed session tokens issued by /login."
  type        = number
  default     = 86400
}
