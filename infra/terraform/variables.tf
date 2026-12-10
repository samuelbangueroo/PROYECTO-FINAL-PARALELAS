variable "aws_region" {
  description = "Región del despliegue."
  type        = string
  default     = "us-east-2"
}

variable "project_name" {
  description = "Nombre único para los recursos nuevos; no importa la EC2 existente."
  type        = string
  default     = "voltrix-telemetria"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,24}$", var.project_name))
    error_message = "Usa entre 3 y 25 caracteres: letras minúsculas, números y guiones."
  }
}

variable "ami_id" {
  description = "AMI de Ubuntu Server 24.04 amd64 de Canonical, fijada por ID y disponible en aws_region."
  type        = string
  validation {
    condition     = can(regex("^ami-([0-9a-f]{8}|[0-9a-f]{17})$", var.ami_id))
    error_message = "Indica un ID de AMI válido de Ubuntu 24.04 x86 en la región seleccionada."
  }
}

variable "instance_type" {
  description = "Instancia x86 de 1 GiB. Confirmar elegibilidad y costes de la cuenta."
  type        = string
  default     = "t3.micro"
  validation {
    condition     = contains(["t2.micro", "t3.micro", "t3a.micro"], var.instance_type)
    error_message = "Usa t2.micro, t3.micro o t3a.micro (x86, 1 GiB)."
  }
}

variable "api_image" {
  description = "Imagen pública GHCR fijada al SHA de 40 caracteres de un commit publicado por CI."
  type        = string
  validation {
    condition     = can(regex("^ghcr\\.io/samuelbangueroo/proyecto-final-paralelas:[0-9a-f]{40}$", var.api_image))
    error_message = "Indica ghcr.io/samuelbangueroo/proyecto-final-paralelas:<SHA completo del commit>."
  }
}

variable "inventario_url" {
  description = "URL base real de Inventario, inyectada en la API mediante .env."
  type        = string
  validation {
    condition     = can(regex("^https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?/?$", var.inventario_url))
    error_message = "Usa una URL HTTP/HTTPS sin credenciales, parámetros ni saltos de línea."
  }
}

variable "api_allowed_cidrs" {
  description = "Redes IPv4 que pueden consumir el puerto 8080."
  type        = set(string)
  default     = ["0.0.0.0/0"]
  validation {
    condition     = length(var.api_allowed_cidrs) > 0 && alltrue([for cidr in var.api_allowed_cidrs : can(cidrnetmask(cidr))])
    error_message = "Incluye al menos un CIDR IPv4 válido."
  }
}

variable "ssh_allowed_cidrs" {
  description = "IPs de administración /32; vacío mantiene SSH cerrado y permite administrar mediante SSM."
  type        = set(string)
  default     = []
  validation {
    condition     = alltrue([for cidr in var.ssh_allowed_cidrs : can(cidrnetmask(cidr)) && endswith(cidr, "/32")])
    error_message = "Cada origen SSH debe ser una dirección IPv4 /32."
  }
}

variable "key_pair_name" {
  description = "Nombre de una key pair existente en esta región, solo si se habilita SSH. Nunca la llave privada."
  type        = string
  default     = null
}
