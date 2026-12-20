config {
  call_module_type = "all"
}

plugin "terraform" {
  enabled = true
  source  = "github.com/terraform-linters/tflint-ruleset-terraform"
  version = "0.17.0"
  preset  = "recommended"
}

# Child modules intentionally inherit Terraform/provider versions from their
# calling roots. Pinning is enforced in the root modules by tofu validate.
rule "terraform_required_version" {
  enabled = false
}

rule "terraform_required_providers" {
  enabled = false
}
