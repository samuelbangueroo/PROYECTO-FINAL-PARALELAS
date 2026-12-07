output "instance_id" {
  description = "ID para Session Manager y para EC2_INSTANCE_ID en el CD existente."
  value       = aws_instance.telemetria.id
}

output "api_url" {
  value = "http://${aws_instance.telemetria.public_ip}:8080"
}

output "health_url" {
  value = "http://${aws_instance.telemetria.public_ip}:8080/health"
}

output "openapi_url" {
  value = "http://${aws_instance.telemetria.public_ip}:8080/openapi.yaml"
}

output "ssm_command" {
  description = "Requiere AWS CLI y el plugin Session Manager en el equipo del administrador."
  value       = "aws ssm start-session --region ${var.aws_region} --target ${aws_instance.telemetria.id}"
}
