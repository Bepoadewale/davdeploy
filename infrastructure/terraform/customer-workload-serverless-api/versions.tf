terraform {
  required_version = ">= 1.7.0"
  # Settings come from the runner's -backend-config flags. Without this block Terraform
  # ignores those flags and keeps state on the runner's local disk.
  backend "s3" {}
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.0" }
  }
}

provider "aws" {
  region  = var.region
  profile = var.customer_profile
}
