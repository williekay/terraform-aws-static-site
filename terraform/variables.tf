variable "project_name" {
  description = "Short name used for resource names and tags."
  type        = string
  default     = "static-site"

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{1,30}[a-z0-9]$", var.project_name))
    error_message = "project_name must be lowercase letters, digits, and hyphens."
  }
}

variable "aws_region" {
  description = "AWS region for the S3 bucket. CloudFront itself is global."
  type        = string
  default     = "ca-central-1"
}

variable "bucket_name" {
  description = "Globally unique S3 bucket name for the site content."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.bucket_name))
    error_message = "bucket_name must follow S3 bucket naming rules."
  }
}

variable "domain_name" {
  description = "Optional custom domain, for example www.example.com. Empty uses the CloudFront domain."
  type        = string
  default     = ""
}

variable "acm_certificate_arn" {
  description = "Optional ACM certificate ARN in us-east-1 for domain_name. Required when domain_name is set."
  type        = string
  default     = ""
}

variable "price_class" {
  description = "CloudFront price class. PriceClass_100 is the cheapest edge set."
  type        = string
  default     = "PriceClass_100"

  validation {
    condition     = contains(["PriceClass_100", "PriceClass_200", "PriceClass_All"], var.price_class)
    error_message = "price_class must be PriceClass_100, PriceClass_200, or PriceClass_All."
  }
}

variable "enable_access_logs" {
  description = "Create a separate private bucket for CloudFront access logs."
  type        = bool
  default     = true
}
