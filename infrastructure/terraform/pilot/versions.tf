terraform {
  required_version = ">= 1.9"
  # Settings come from the runner's -backend-config flags. Without this block Terraform
  # ignores those flags and keeps state on the runner's local disk.
  backend "s3" {}
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.0" }
    tls = { source = "hashicorp/tls", version = "~> 4.0" }
  }
}
provider "aws" { region = var.region }
