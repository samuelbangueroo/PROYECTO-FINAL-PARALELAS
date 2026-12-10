# Planes con proveedor simulado: no usan credenciales ni crean recursos AWS.
mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = { names = ["us-east-2a"] }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_data "aws_ami" {
    defaults = { id = "ami-00000000000000001" }
  }
}

variables {
  ami_id         = "ami-00000000000000001"
  api_image      = "ghcr.io/samuelbangueroo/proyecto-final-paralelas:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  inventario_url = "http://inventario.example:7060"
}

run "plan_por_defecto" {
  command = plan

  assert {
    condition     = length(aws_vpc_security_group_ingress_rule.ssh) == 0
    error_message = "SSH debe permanecer cerrado por defecto."
  }
  assert {
    condition     = alltrue([for r in aws_vpc_security_group_ingress_rule.api : r.from_port == 8080 && r.to_port == 8080])
    error_message = "El acceso público solo debe abrir el puerto de la API."
  }
  assert {
    condition     = aws_instance.telemetria.metadata_options[0].http_tokens == "required" && aws_instance.telemetria.root_block_device[0].encrypted
    error_message = "La instancia debe exigir IMDSv2 y cifrar su disco."
  }
  assert {
    condition     = aws_instance.telemetria.instance_type == "t3.micro"
    error_message = "La configuración por defecto debe conservar el tamaño de 1 GiB."
  }
}

run "ssh_sin_llave" {
  command = plan
  variables {
    ssh_allowed_cidrs = ["203.0.113.10/32"]
  }
  expect_failures = [aws_instance.telemetria]
}

run "ssh_acotado" {
  command = plan
  variables {
    ssh_allowed_cidrs = ["203.0.113.10/32"]
    key_pair_name     = "llave-existente"
  }
  assert {
    condition     = length(aws_vpc_security_group_ingress_rule.ssh) == 1 && aws_vpc_security_group_ingress_rule.ssh["203.0.113.10/32"].from_port == 22
    error_message = "SSH solo debe abrirse para la IP /32 autorizada."
  }
}
