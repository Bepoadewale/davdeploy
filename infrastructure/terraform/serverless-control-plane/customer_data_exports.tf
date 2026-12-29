locals {
  customer_data_export_bucket_name = "${local.name}-customer-exports-${data.aws_caller_identity.current.account_id}-${var.region}"
}

resource "aws_s3_bucket" "customer_data_exports" {
  bucket = local.customer_data_export_bucket_name
  tags   = merge(local.common_tags, { Purpose = "customer-data-exports" })
}

resource "aws_s3_bucket_public_access_block" "customer_data_exports" {
  bucket                  = aws_s3_bucket.customer_data_exports.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "customer_data_exports" {
  bucket = aws_s3_bucket.customer_data_exports.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "customer_data_exports" {
  bucket = aws_s3_bucket.customer_data_exports.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "customer_data_exports" {
  bucket = aws_s3_bucket.customer_data_exports.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "customer_data_exports" {
  bucket = aws_s3_bucket.customer_data_exports.id

  rule {
    id     = "expire-customer-exports"
    status = "Enabled"

    filter {
      prefix = "workspace-exports/"
    }

    expiration {
      days = 7
    }

    noncurrent_version_expiration {
      noncurrent_days = 1
    }
  }
}

data "aws_iam_policy_document" "customer_data_exports" {
  statement {
    sid    = "DenyInsecureTransport"
    effect = "Deny"

    principals {
      type        = "AWS"
      identifiers = ["*"]
    }

    actions = ["s3:*"]

    resources = [
      aws_s3_bucket.customer_data_exports.arn,
      "${aws_s3_bucket.customer_data_exports.arn}/*",
    ]

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "customer_data_exports" {
  bucket = aws_s3_bucket.customer_data_exports.id
  policy = data.aws_iam_policy_document.customer_data_exports.json

  depends_on = [aws_s3_bucket_public_access_block.customer_data_exports]
}
