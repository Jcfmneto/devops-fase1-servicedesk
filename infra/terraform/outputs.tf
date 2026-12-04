output "alb_dns_name" {
  description = "URL publica da API"
  value       = "http://${aws_lb.main.dns_name}"
}

output "ecr_repository_url" {
  value = aws_ecr_repository.app.repository_url
}

output "ecs_cluster_name" {
  value = aws_ecs_cluster.main.name
}

output "db_endpoint" {
  value     = aws_db_instance.main.address
  sensitive = true
}

output "github_deploy_role_arn" {
  description = "Valor da variável AWS_DEPLOY_ROLE_ARN no environment production do GitHub"
  value       = aws_iam_role.github_deploy.arn
}

output "cloudwatch_dashboard" {
  value = "https://${var.aws_region}.console.aws.amazon.com/cloudwatch/home#dashboards:name=${aws_cloudwatch_dashboard.main.dashboard_name}"
}
