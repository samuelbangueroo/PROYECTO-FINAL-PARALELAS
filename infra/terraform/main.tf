data "aws_partition" "current" {}

data "aws_availability_zones" "available" {
  state = "available"
}

data "aws_ami" "ubuntu" {
  owners = ["099720109477"] # Canonical

  filter {
    name   = "image-id"
    values = [var.ami_id]
  }

  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
  filter {
    name   = "architecture"
    values = ["x86_64"]
  }
  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

resource "aws_vpc" "telemetria" {
  cidr_block           = "10.42.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = var.project_name }
}

resource "aws_subnet" "public" {
  vpc_id                  = aws_vpc.telemetria.id
  cidr_block              = "10.42.1.0/24"
  availability_zone       = data.aws_availability_zones.available.names[0]
  map_public_ip_on_launch = true
}

resource "aws_internet_gateway" "public" {
  vpc_id = aws_vpc.telemetria.id
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.telemetria.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.public.id
  }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

resource "aws_security_group" "telemetria" {
  name_prefix = "${var.project_name}-"
  description = "API publica; PostgreSQL solo en la red interna de Compose"
  vpc_id      = aws_vpc.telemetria.id
}

resource "aws_vpc_security_group_ingress_rule" "api" {
  for_each          = var.api_allowed_cidrs
  security_group_id = aws_security_group.telemetria.id
  cidr_ipv4         = each.value
  from_port         = 8080
  to_port           = 8080
  ip_protocol       = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "ssh" {
  for_each          = var.ssh_allowed_cidrs
  security_group_id = aws_security_group.telemetria.id
  cidr_ipv4         = each.value
  from_port         = 22
  to_port           = 22
  ip_protocol       = "tcp"
}

resource "aws_vpc_security_group_egress_rule" "outbound" {
  security_group_id = aws_security_group.telemetria.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

resource "aws_iam_role" "instance" {
  name_prefix = "${var.project_name}-"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.instance.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "instance" {
  name_prefix = "${var.project_name}-"
  role        = aws_iam_role.instance.name
}

resource "aws_instance" "telemetria" {
  ami                         = data.aws_ami.ubuntu.id
  instance_type               = var.instance_type
  subnet_id                   = aws_subnet.public.id
  vpc_security_group_ids      = [aws_security_group.telemetria.id]
  associate_public_ip_address = true
  iam_instance_profile        = aws_iam_instance_profile.instance.name
  key_name                    = var.key_pair_name
  user_data_replace_on_change = true

  user_data = replace(templatefile("${path.module}/bootstrap.sh.tftpl", {
    compose_base64 = filebase64("${path.module}/../../docker-compose.yml")
    ec2_base64     = filebase64("${path.module}/../../compose.ec2.yml")
    deploy_base64  = base64encode(replace(file("${path.module}/../../scripts/deploy.sh"), "\r\n", "\n"))
    config_base64  = base64encode(jsonencode({ api_image = var.api_image, inventario_url = var.inventario_url }))
  }), "\r\n", "\n")

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 12
    encrypted   = true
  }

  credit_specification {
    cpu_credits = "standard"
  }

  lifecycle {
    precondition {
      condition     = length(var.ssh_allowed_cidrs) == 0 || (var.key_pair_name != null && var.key_pair_name != "")
      error_message = "Configura key_pair_name antes de abrir SSH."
    }
    precondition {
      condition     = length(var.ssh_allowed_cidrs) > 0 || var.key_pair_name == null
      error_message = "Si configuras una llave SSH, indica también las IPs /32 autorizadas."
    }
  }

  tags = { Name = var.project_name }
  depends_on = [
    aws_route_table_association.public,
    aws_iam_role_policy_attachment.ssm,
    aws_vpc_security_group_egress_rule.outbound,
  ]
}
