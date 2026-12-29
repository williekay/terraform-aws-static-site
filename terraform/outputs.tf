output "cloudfront_domain_name" {
  description = "Domain to point DNS at, or to open directly when no custom domain is set."
  value       = aws_cloudfront_distribution.site.domain_name
}

output "cloudfront_distribution_id" {
  description = "Distribution ID, needed for cache invalidations after a deploy."
  value       = aws_cloudfront_distribution.site.id
}

output "site_bucket_name" {
  description = "Bucket to sync the built site into, for example with aws s3 sync."
  value       = aws_s3_bucket.site.id
}

output "site_url" {
  description = "HTTPS URL of the site."
  value       = var.domain_name != "" ? "https://${var.domain_name}" : "https://${aws_cloudfront_distribution.site.domain_name}"
}
