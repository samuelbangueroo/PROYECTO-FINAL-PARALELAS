# EC2 reproducible con Terraform

Este módulo crea una infraestructura nueva para Telemetría. No importa ni cambia
la instancia actual `18.188.183.183`. No modifica el código de la API.

## Qué crea

- VPC, subred pública, Internet Gateway y tabla de rutas propias.
- Security Group: API en 8080; SSH cerrado por defecto. PostgreSQL no se publica.
- Rol de instancia con `AmazonSSMManagedInstanceCore` para administración por SSM.
  No concede permisos administrativos sobre la cuenta AWS.
- Ubuntu Server 24.04 x86, instancia micro de 1 GiB, disco gp3 cifrado de 12 GiB
  e IMDSv2 obligatorio. Los créditos CPU están en modo standard.
- Arranque automático con cloud-init: Docker Engine y Compose del repositorio
  oficial, 1 GiB de swap persistente y despliegue en `/opt/voltrix`.
- API y PostgreSQL en la misma red Compose, migraciones, volumen PostgreSQL,
  límites de 256 MiB por contenedor y políticas de reinicio del Compose existente.
- Configuración de Inventario por `.env`. Contraseña aleatoria generada dentro
  de EC2 y archivo con permisos 0600; no se incluye en user-data ni en Terraform.

Reutiliza los archivos del repositorio: `docker-compose.yml`, `compose.ec2.yml`
y `scripts/deploy.sh`. El arranque descarga una imagen GHCR ya publicada y pública,
fijada al SHA completo del commit; no necesita clonar el repo ni una llave privada.

## Requisitos

Instalar [Terraform](https://developer.hashicorp.com/terraform/install) >= 1.7 y
configurar credenciales AWS por el mecanismo habitual del proveedor (perfil,
SSO o variables de entorno). No escribir credenciales en los archivos `.tf`.
La identidad que ejecuta Terraform necesita crear los recursos de EC2/VPC e IAM
definidos aquí y pasar el rol a EC2. La política SSM de la instancia no autoriza
por sí sola al administrador a abrir sesiones o al workflow a enviar comandos.

Confirmar región, presupuesto y elegibilidad de la instancia en la cuenta.
EC2, almacenamiento y la IPv4 pública pueden generar costes: no se presupone
que ninguna cuenta esté en capa gratuita.

## Preparar y validar (sin crear recursos)

Desde la raíz del repositorio, en PowerShell:

```powershell
Copy-Item infra/terraform/terraform.tfvars.example infra/terraform/terraform.tfvars
# Editar terraform.tfvars: AMI, imagen publicada, URL de Inventario y acceso.
terraform -chdir=infra/terraform init
terraform -chdir=infra/terraform fmt -check -recursive
terraform -chdir=infra/terraform validate
terraform -chdir=infra/terraform test
terraform -chdir=infra/terraform plan -out=despliegue.tfplan
```

Las pruebas usan un proveedor simulado: no hacen llamadas a AWS. `plan` sí consulta
la cuenta para verificar la AMI fijada y la zona disponible, pero no crea recursos. Conservar
`.terraform.lock.hcl` para fijar la versión del proveedor; no publicar tfvars,
planes ni estados. `ami_id` es obligatorio y debe corresponder a Ubuntu Server
24.04 amd64 de Canonical en la región elegida. Cambiarlo es una decisión explícita;
no se selecciona automáticamente una versión más reciente.

## Crear el entorno

Revisar el plan completo antes de ejecutar:

```powershell
terraform -chdir=infra/terraform apply despliegue.tfplan
terraform -chdir=infra/terraform output
$health = terraform -chdir=infra/terraform output -raw health_url
Invoke-RestMethod $health
```

`apply` termina cuando EC2 está creada; cloud-init puede seguir instalando paquetes
y descargando imágenes durante unos minutos. No confundir ese estado con una API
lista. Si `/health` aún no responde, revisar el arranque mediante Session Manager
de la consola AWS (o el comando `ssm_command` de los outputs):

```bash
sudo cloud-init status --wait --long
sudo tail -n 100 /var/log/cloud-init-output.log
sudo test -f /opt/voltrix/bootstrap-completado
sudo swapon --show
free -m
sudo docker ps
sudo docker stats --no-stream
curl --fail http://127.0.0.1:8080/health
sudo ss -lntp
```

El marcador solo se crea después de que `deploy.sh` comprueba la salud de la API.
Guardar estas salidas como evidencia. Verificar ingesta y consulta con un lote
pequeño de activos válidos de Inventario; los benchmarks se ejecutan localmente.
Actualizar el directorio compartido con las URLs de los outputs. La IP pública
puede cambiar al detener y arrancar la instancia; no se crea una Elastic IP.

## SSH opcional

Si se necesita SSH, indicar el nombre de una key pair existente en la región y
la IP pública `/32` del administrador en `terraform.tfvars`. Terraform no lee
ni sube el archivo `.pem`. Por defecto solo se administra por SSM, sin puerto 22.

## Integración con el CD existente

El despliegue conserva `/opt/voltrix`, Compose y SSM que usa
`.github/workflows/deploy.yml`. Para dirigir futuros despliegues a esta instancia,
actualizar deliberadamente `EC2_INSTANCE_ID` con el output correspondiente y
`AWS_REGION`. El rol OIDC del workflow debe autorizar `ssm:SendCommand` sobre la
nueva instancia; este módulo no cambia su política ni redirige el CD actual.

Las actualizaciones habituales de imagen se realizan con ese CD. Cambiar AMI o
user-data en Terraform puede reemplazar la instancia: revisar el plan. El volumen
Docker está en el disco de EC2; reemplazar o destruir la instancia elimina esa
base. Respaldar los datos necesarios antes de una sustitución.

## Qué demuestra esta entrega

Los archivos cubren la creación y preparación de EC2 como IaC. `fmt`, `validate`
y las pruebas simuladas verifican configuración y restricciones, pero no prueban
el arranque real en AWS. La evidencia de reproducción queda completa al ejecutar
un `apply` autorizado y comprobar cloud-init, swap, contenedores y `/health`.

Referencias: [aws_instance](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/instance),
[Docker en Ubuntu](https://docs.docker.com/engine/install/ubuntu/),
[SSM Agent en Ubuntu](https://docs.aws.amazon.com/systems-manager/latest/userguide/agent-install-ubuntu.html).
