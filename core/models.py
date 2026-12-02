from django.core.serializers import python
from django.db import models
from django.utils import timezone
import uuid

class RegistrosFacialesUsuarios(models.Model):

    id_registro_facial_usuario = models.AutoField(
        primary_key=True
    )

    id_usuario = models.OneToOneField(
        'Usuarios',
        models.CASCADE,
        db_column='id_usuario',
        related_name='registro_facial'
    )

    embedding = models.BinaryField()

    activo = models.BooleanField(default=True)

    fecha_registro = models.DateTimeField()

    fecha_actualizacion = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'registros_faciales_usuarios'


class EstadoPosturaPaciente(models.Model):
    id_estado_postura = models.AutoField(primary_key=True)

    id_paciente = models.OneToOneField(
        'Pacientes',
        models.DO_NOTHING,
        db_column='id_paciente',
        related_name='estado_postura'
    )

    id_camara = models.ForeignKey(
        'Camaras',
        models.DO_NOTHING,
        db_column='id_camara'
    )

    id_habitacion = models.ForeignKey(
        'Habitaciones',
        models.DO_NOTHING,
        db_column='id_habitacion'
    )

    postura_actual = models.CharField(max_length=30)

    confianza = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        blank=True,
        null=True
    )

    fecha_actualizacion = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'estado_postura_paciente'

    def __str__(self):
        return f'Paciente {self.id_paciente_id} - {self.postura_actual}'

        
class Actividades(models.Model):
    id_actividad = models.AutoField(primary_key=True)
    id_bitacora = models.ForeignKey('Bitacora', models.DO_NOTHING, db_column='id_bitacora', blank=True, null=True)
    nombre = models.CharField(max_length=255)
    descripcion = models.CharField()
    fecha_hora = models.DateTimeField()
    estado = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'actividades'


class AplicacionMedicamento(models.Model):
    id_aplicacion = models.AutoField(primary_key=True)
    id_medicamento_medicamento = models.IntegerField(blank=True, null=True)
    id_inventario = models.ForeignKey('Inventario', models.DO_NOTHING, db_column='id_inventario', blank=True, null=True)
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario', blank=True, null=True)
    fecha_hora = models.DateTimeField()
    cantidad_aplicada = models.IntegerField(default=1)
    dosis_administrada = models.CharField()
    via_administracion = models.CharField()
    estado = models.BooleanField()
    observacion = models.CharField()

    class Meta:
        managed = False
        db_table = 'aplicacion_medicamento'


class AplicacionMedicamentos(models.Model):
    id_aplicacion = models.AutoField(primary_key=True)
    fecha = models.CharField()
    hora = models.CharField()
    estado = models.CharField()
    observaciones = models.CharField()
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'aplicacion_medicamentos'


class AsignacionPacienteCuidador(models.Model):
    id_asignacion = models.AutoField(primary_key=True)
    id_paciente = models.ForeignKey('Pacientes', models.DO_NOTHING, db_column='id_paciente', blank=True, null=True)
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario', blank=True, null=True)
    fecha_inicio = models.DateTimeField()
    fecha_fin = models.DateTimeField()
    estado = models.CharField()
    observaciones = models.CharField()
    id_grupo_asignacion = models.CharField(max_length=36, blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'asignacion_paciente_cuidador'
        

class AsignacionTurnoUsuario(models.Model):
    id_asignacion_turno_usuario = models.AutoField(primary_key=True)
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario', blank=True, null=True)
    id_turno = models.ForeignKey('Turnos', models.DO_NOTHING, db_column='id_turno', blank=True, null=True)
    fecha = models.DateField()
    estado = models.CharField()
    id_grupo_asignacion = models.CharField(max_length=36, blank=True, null=True)
    fecha_hora_llegada = models.DateTimeField(blank=True,null=True)
    class Meta:
        managed = False
        db_table = 'asignacion_turno_usuario'


class AuthGroup(models.Model):
    name = models.CharField(unique=True, max_length=150)

    class Meta:
        managed = False
        db_table = 'auth_group'


class AuthGroupPermissions(models.Model):
    id = models.BigAutoField(primary_key=True)
    group = models.ForeignKey(AuthGroup, models.DO_NOTHING)
    permission = models.ForeignKey('AuthPermission', models.DO_NOTHING)

    class Meta:
        managed = False
        db_table = 'auth_group_permissions'
        unique_together = (('group', 'permission'),)


class AuthPermission(models.Model):
    name = models.CharField(max_length=255)
    content_type = models.ForeignKey('DjangoContentType', models.DO_NOTHING)
    codename = models.CharField(max_length=100)

    class Meta:
        managed = False
        db_table = 'auth_permission'
        unique_together = (('content_type', 'codename'),)


class AuthUser(models.Model):
    password = models.CharField(max_length=128)
    last_login = models.DateTimeField(blank=True, null=True)
    is_superuser = models.BooleanField()
    username = models.CharField(unique=True, max_length=150)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    email = models.CharField(max_length=254)
    is_staff = models.BooleanField()
    is_active = models.BooleanField()
    date_joined = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'auth_user'


class AuthUserGroups(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(AuthUser, models.DO_NOTHING)
    group = models.ForeignKey(AuthGroup, models.DO_NOTHING)

    class Meta:
        managed = False
        db_table = 'auth_user_groups'
        unique_together = (('user', 'group'),)


class AuthUserUserPermissions(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(AuthUser, models.DO_NOTHING)
    permission = models.ForeignKey(AuthPermission, models.DO_NOTHING)

    class Meta:
        managed = False
        db_table = 'auth_user_user_permissions'
        unique_together = (('user', 'permission'),)


class Bitacora(models.Model):
    id_bitacora = models.AutoField(primary_key=True)
    estado = models.BooleanField()
    tipo_registro = models.CharField()
    descripcion = models.CharField()
    fecha_hora = models.DateTimeField()
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario', blank=True, null=True)
    id_paciente = models.ForeignKey('Pacientes', models.DO_NOTHING, db_column='id_paciente', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'bitacora'


class DetalleEntregaInsumos(models.Model):
    id_detalle_entrega_insumos = models.AutoField(primary_key=True)
    id_insumo = models.ForeignKey('Insumos', models.DO_NOTHING, db_column='id_insumo', blank=True, null=True)
    cantidad = models.IntegerField()
    fecha_vencimiento = models.DateField()
    id_entrega_insumo = models.ForeignKey('EntregaInsumo', models.DO_NOTHING, db_column='id_entrega_insumo', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'detalle_entrega_insumos'


class DetalleEntregaMedicamento(models.Model):
    id_detalle_entrega_medicamento = models.AutoField(primary_key=True)
    id_entrega_medica = models.ForeignKey('EntregaMedica', models.DO_NOTHING, db_column='id_entrega_medica', blank=True, null=True)
    id_medicamentos = models.ForeignKey('Medicamentos', models.DO_NOTHING, db_column='id_medicamentos', blank=True, null=True)
    cantidad = models.IntegerField()
    fecha_vencimiento = models.DateField()

    class Meta:
        managed = False
        db_table = 'detalle_entrega_medicamento'


class Diagnosticos(models.Model):
    id_diagnostico = models.AutoField(primary_key=True)
    id_historia_clinica = models.ForeignKey('HistoriaClinicas', models.DO_NOTHING, db_column='id_historia_clinica', blank=True, null=True)
    id_enfermedad = models.ForeignKey('Enfermedades', models.DO_NOTHING, db_column='id_enfermedad', blank=True, null=True)
    descripcion = models.CharField()
    estado = models.BooleanField()
    fecha_diagnostico = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'diagnosticos'


class DisponibilidadUsuario(models.Model):
    id_disponibilidad = models.AutoField(primary_key=True)
    id_usuario = models.ForeignKey('Usuarios', models.CASCADE, db_column='id_usuario')
    dia_semana = models.CharField(max_length=15)
    hora_inicio = models.TimeField()
    hora_fin = models.TimeField()

    class Meta:
        managed = False
        db_table = 'disponibilidad_usuario'


class DjangoAdminLog(models.Model):
    action_time = models.DateTimeField()
    object_id = models.TextField(blank=True, null=True)
    object_repr = models.CharField(max_length=200)
    action_flag = models.SmallIntegerField()
    change_message = models.TextField()
    content_type = models.ForeignKey('DjangoContentType', models.DO_NOTHING, blank=True, null=True)
    user = models.ForeignKey(AuthUser, models.DO_NOTHING)

    class Meta:
        managed = False
        db_table = 'django_admin_log'


class DjangoContentType(models.Model):
    app_label = models.CharField(max_length=100)
    model = models.CharField(max_length=100)

    class Meta:
        managed = False
        db_table = 'django_content_type'
        unique_together = (('app_label', 'model'),)


class DjangoMigrations(models.Model):
    id = models.BigAutoField(primary_key=True)
    app = models.CharField(max_length=255)
    name = models.CharField(max_length=255)
    applied = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'django_migrations'


class DjangoSession(models.Model):
    session_key = models.CharField(primary_key=True, max_length=40)
    session_data = models.TextField()
    expire_date = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'django_session'



class Enfermedades(models.Model):
    id_enfermedad = models.AutoField(primary_key=True)
    nombre = models.CharField(max_length=100)
    descripcion = models.CharField(max_length=200)
    estado = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'enfermedades'


class EntregaInsumo(models.Model):
    id_entrega_insumo = models.AutoField(primary_key=True)
    fehca_entrega = models.DateTimeField()
    observaciones = models.CharField(max_length=200)
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'entrega_insumo'


class EntregaMedica(models.Model):
    id_entrega_medica = models.AutoField(primary_key=True)
    id_paciente = models.ForeignKey('Pacientes', models.DO_NOTHING, db_column='id_paciente', blank=True, null=True)
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario', blank=True, null=True)
    fecha_entrega = models.DateTimeField()
    observaciones = models.CharField(max_length=200)
    estado = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'entrega_medica'


class EventosAdversos(models.Model):
    id_evento_adverso = models.AutoField(primary_key=True)
    id_bitacora = models.ForeignKey(Bitacora, models.DO_NOTHING, db_column='id_bitacora', blank=True, null=True)
    id_evento = models.CharField(blank=True, null=True)
    id_tipo_emergencia = models.ForeignKey('TipoEmergencia', models.DO_NOTHING, db_column='id_tipo_emergencia', blank=True, null=True)
    fecha_hora = models.DateTimeField()
    descripcion = models.CharField(max_length=200)
    acciones_realizadas = models.CharField(max_length=200)
    estado = models.CharField(max_length=50 )

    class Meta:
        managed = False
        db_table = 'eventos_adversos'


class FamiliarResponsable(models.Model):
    id_familiar_responsable = models.AutoField(primary_key=True)
    id_paciente = models.ForeignKey('Pacientes', models.CASCADE, db_column='id_paciente')
    nombres = models.CharField(max_length=100)
    apellidos = models.CharField(max_length=100)
    parentesco = models.CharField(max_length=50)
    telefono_uno = models.CharField(max_length=20)
    telefono_dos = models.CharField(max_length=20, blank=True, null=True)
    direccion = models.CharField(max_length=200, blank=True, null=True)
    correo = models.CharField(max_length=150, blank=True, null=True)
    municipio = models.CharField(max_length=100, blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'familiar_responsable'

class GrupoMedicacion(models.Model):
    id_grupo = models.AutoField(primary_key=True)
    nombre = models.CharField(max_length=100)
    descripcion = models.CharField(max_length=255, blank=True, null=True)
    hora_administracion = models.TimeField()
    estado = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'grupo_medicacion'


class HistoriaClinicas(models.Model):
    id_historia_clinica = models.AutoField(primary_key=True)
    fecha_apertura = models.DateTimeField()
    antecedentes = models.TextField(blank=True, default='')
    alergias = models.TextField(blank=True, default='')
    observaciones = models.TextField(blank=True, default='')
    estado = models.BooleanField()
    id_paciente = models.ForeignKey('Pacientes', models.DO_NOTHING, db_column='id_paciente', blank=True, null=True)
    rangos_vitales_json = models.JSONField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'historia_clinicas'

class DocumentosHistoriaClinica(models.Model):
    id_documento = models.AutoField(primary_key=True)
    id_paciente = models.ForeignKey('Pacientes', models.DO_NOTHING, db_column='id_paciente')
    archivo = models.FileField(
    upload_to='documentos_historia_clinica/',
    max_length=500
)
    nombre_archivo = models.CharField(max_length=255)
    fecha_subida = models.DateTimeField(auto_now_add=True)
    descripcion = models.CharField(max_length=500, blank=True, null=True)
    estado = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'documentos_historia_clinica'

class ImagenesEventoAdverso(models.Model):
    id_imagen = models.AutoField(primary_key=True)
    id_evento_adverso = models.ForeignKey(EventosAdversos, models.DO_NOTHING, db_column='id_evento_adverso', blank=True, null=True)
    url_imagen = models.CharField(max_length=200)
    descripcion = models.CharField(max_length=200)
    fecha_subida = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'imagenes_evento_adverso'


class Insumos(models.Model):
    id_insumo = models.AutoField(primary_key=True)
    id_tipo_insumo = models.ForeignKey('TipoInsumo', models.DO_NOTHING, db_column='id_tipo_insumo', blank=True, null=True)
    nombre = models.CharField(max_length=100)
    descripcion = models.CharField(max_length=200)
    unidad_medida = models.CharField(max_length=50)
    estado = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'insumos'


class Inventario(models.Model):
    id_inventario = models.AutoField(primary_key=True)

    id_paciente = models.ForeignKey(
        'Pacientes',
        models.DO_NOTHING,
        db_column='id_paciente',
        blank=True,
        null=True
    )

    id_medicamentos = models.ForeignKey(
        'Medicamentos',
        models.DO_NOTHING,
        db_column='id_medicamentos',
        blank=True,
        null=True
    )

    id_elemento = models.ForeignKey(
        'ElementosPaciente',
        models.DO_NOTHING,
        db_column='id_elemento',
        blank=True,
        null=True
    )

    cantidad_actual = models.IntegerField()
    cantidad_minima = models.IntegerField()
    fecha_ultimo_ingreso = models.DateTimeField()

    fecha_vencimiento = models.DateField(
        blank=True,
        null=True
    )

    estado = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'inventario'

class Medicamentos(models.Model):
    id_medicamentos = models.AutoField(primary_key=True)
    nombre = models.CharField()
    descripcion = models.CharField()
    principio_activo = models.CharField()
    concentracion = models.CharField()
    presentacion = models.CharField()
    estado = models.BooleanField()
    unidad_medida = models.CharField()

    class Meta:
        managed = False
        db_table = 'medicamentos'


class MovimientoInsumo(models.Model):
    id_movimiento_insumo = models.AutoField(primary_key=True)
    id_insumo = models.ForeignKey(Insumos, models.DO_NOTHING, db_column='id_insumo', blank=True, null=True)
    id_detalle_entrega_insumos = models.ForeignKey(DetalleEntregaInsumos, models.DO_NOTHING, db_column='id_detalle_entrega_insumos', blank=True, null=True)
    tipo_insumo = models.CharField()
    cantidad = models.IntegerField()
    fecha_movimiento = models.DateTimeField()
    observacion = models.CharField()

    class Meta:
        managed = False
        db_table = 'movimiento_insumo'

class FormulacionMedicamentos(models.Model):
    id_formulacion = models.AutoField(primary_key=True)
    fecha = models.DateField()
    dosis = models.CharField()
    via = models.CharField()
    hora_administrada = models.TimeField()
    presentacion = models.CharField()
    actual_administrado = models.BooleanField()
    suspendido_fecha = models.DateField(blank=True, null=True)
    id_medicamentos = models.ForeignKey('Medicamentos', models.DO_NOTHING, db_column='id_medicamentos', blank=True, null=True)
    id_grupo = models.ForeignKey('GrupoMedicacion', models.DO_NOTHING, db_column='id_grupo', blank=True, null=True)
    id_paciente = models.ForeignKey('Pacientes', models.DO_NOTHING, db_column='id_paciente', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'formulacion_medicamentos'


class MovimientoMedicamento(models.Model):
    id_movimiento = models.AutoField(primary_key=True)
    id_inventario = models.ForeignKey(Inventario, models.DO_NOTHING, db_column='id_inventario', blank=True, null=True)
    id_detalle_entrega_medicamento = models.ForeignKey(DetalleEntregaMedicamento, models.DO_NOTHING, db_column='id_detalle_entrega_medicamento', blank=True, null=True)
    cantidad = models.IntegerField()
    fecha_movimiento = models.DateTimeField()
    observaciones = models.CharField()

    class Meta:
        managed = False
        db_table = 'movimiento_medicamento'

class Notificaciones(models.Model):
    id_notificacion = models.AutoField(primary_key=True)
    titulo = models.CharField()
    tipo = models.CharField()
    mensaje = models.CharField()
    enviar_correo = models.BooleanField()
    fecha_hora = models.DateTimeField()
    estado = models.BooleanField()
    id_paciente = models.ForeignKey('Pacientes', models.DO_NOTHING, db_column='id_paciente', blank=True, null=True)
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'notificaciones'


class NotificacionDestinatario(models.Model):
    id_notificacion_destinatario = models.AutoField(primary_key=True)
    leida = models.BooleanField()
    fecha_lectura = models.DateTimeField(blank=True, null=True)
    id_notificacion = models.ForeignKey(Notificaciones, models.DO_NOTHING, db_column='id_notificacion', blank=True, null=True)
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'notificacion_destinatario'


class Pacientes(models.Model):
    id_paciente = models.AutoField(primary_key=True)
    nombre = models.CharField()
    apellido = models.CharField()
    eps = models.CharField()
    sede = models.CharField()
    fecha_ingreso = models.DateTimeField()
    habitacion = models.IntegerField()
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario', blank=True, null=True)
    tipo_documento = models.CharField()
    numero_documento = models.CharField()
    fecha_nacimiento = models.DateField()
    genero = models.CharField()
    grupo_sanguineo = models.CharField(max_length=5, blank=True, null=True)
    rh = models.CharField(max_length=5, blank=True, null=True)
    cama = models.IntegerField()
    estado = models.BooleanField()
    foto = models.CharField(blank=True, null=True)
    id_sede = models.ForeignKey('Sedes', models.DO_NOTHING, db_column='id_sede', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'pacientes'

class RegistrosFaciales(models.Model):
    id_registro_facial = models.AutoField(primary_key=True)

    id_paciente = models.ForeignKey(
        'Pacientes',
        models.DO_NOTHING,
        db_column='id_paciente',
        related_name='registros_faciales'
    )

    # Embedding facial cifrado
    embedding = models.BinaryField()

    # Referencia de la fotografía en Cloudinary
    url_fotografia = models.TextField()
    public_id = models.CharField(max_length=255)

    #tipo de fotografia (perfil, frontal, etc.)
    tipo_fotografia = models.CharField(
    max_length=20,
    null=True,
    blank=True
)

    # Estado del registro
    activo = models.BooleanField(default=True)

    # Fechas de control
    fecha_registro = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        managed = False
        db_table = 'registros_faciales'

    def __str__(self):
        return f'Registro facial {self.id_registro_facial} - Paciente {self.id_paciente_id}'

class PerfilProfesional(models.Model):
    id_perfil_profesional = models.AutoField(primary_key=True)
    id_usuario = models.OneToOneField('Usuarios', models.CASCADE, db_column='id_usuario')
    especialidad = models.CharField(max_length=100, blank=True, null=True)
    licencia = models.CharField(max_length=100, blank=True, null=True)
    experiencia = models.IntegerField(blank=True, null=True)
    institucion = models.CharField(max_length=150, blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'perfil_profesional'


class Permisos(models.Model):
    id_permisos = models.AutoField(primary_key=True)
    nombre = models.CharField()
    descripcion = models.CharField()

    class Meta:
        managed = False
        db_table = 'permisos'


class PermisosRol(models.Model):
    id_permisos_rol = models.AutoField(primary_key=True)
    id_permisos = models.ForeignKey(Permisos, models.DO_NOTHING, db_column='id_permisos', blank=True, null=True)
    id_rol = models.ForeignKey('Roles', models.DO_NOTHING, db_column='id_rol', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'permisos_rol'


class Roles(models.Model):
    id_rol = models.AutoField(primary_key=True)
    nombre = models.CharField()
    descripcion = models.CharField()
    estado = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'roles'

class Usuarios(models.Model):
    id_usuario = models.AutoField(primary_key=True)
    id_rol = models.ForeignKey(
        'Roles',
        models.DO_NOTHING,
        db_column='id_rol',
        blank=True,
        null=True
    )
    tipo_documento = models.CharField()
    numero_documento = models.CharField()
    nombres = models.CharField()
    apellidos = models.CharField()
    correo = models.CharField()
    telefono = models.CharField(blank=True, null=True)
    fecha_ingreso = models.DateTimeField()
    estado = models.BooleanField()
    contrasena = models.CharField(max_length=255, blank=True, null=True)
    foto = models.TextField(blank=True, null=True)
    id_sede = models.ForeignKey(
        'Sedes',
        models.DO_NOTHING,
        db_column='id_sede',
        blank=True,
        null=True
    )
    class Meta:
        managed = False
        db_table = 'usuarios'

class Documentos(models.Model):
    id_documento = models.AutoField(primary_key=True)
    id_usuario = models.ForeignKey(
        'Usuarios',
        models.DO_NOTHING,
        db_column='id_usuario'
    )
    cedula = models.CharField(max_length=500, blank=True, null=True)
    tarjeta_profesional = models.CharField(max_length=500, blank=True, null=True)
    antecedentes = models.CharField(max_length=500, blank=True, null=True)
    hoja_de_vida = models.CharField(max_length=500, blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'documentos'



class SignosVitales(models.Model):
    id_signos_vitales = models.AutoField(primary_key=True)
    id_bitacora = models.ForeignKey(Bitacora, models.DO_NOTHING, db_column='id_bitacora', blank=True, null=True)
    temperatura = models.CharField()
    presion_sistolica = models.CharField()
    presion_diastolica = models.CharField()
    frecuencia_cardiaca = models.CharField()
    frecuencia_respiratoria = models.CharField()
    saturacion_oxigeno = models.CharField()
    peso = models.CharField()
    fecha_hora = models.DateTimeField()
    observaciones = models.CharField()
    alerta_generada = models.TextField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'signos_vitales'


class TipoEmergencia(models.Model):
    id_tipo_emergencia = models.AutoField(primary_key=True)
    nombre = models.CharField()
    descripcion = models.CharField()
    nivel = models.CharField()
    estado = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'tipo_emergencia'

class CierreTurno(models.Model):
    id_cierre_turno = models.AutoField(primary_key=True)
    fecha_hora = models.DateTimeField()
    observaciones = models.CharField(blank=True, null=True)
    confirmo_revision = models.CharField()
    estado = models.CharField()
    id_asignacion_turno_usuario = models.ForeignKey('AsignacionTurnoUsuario', models.DO_NOTHING, db_column='id_asignacion_turno_usuario', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'cierre_turno'


class TipoEvento(models.Model):
    id_tipo_evento = models.AutoField(primary_key=True)
    nombre = models.CharField()
    descripcion = models.CharField()
    estado = models.CharField()

    class Meta:
        managed = False
        db_table = 'tipo_evento'


class TipoInsumo(models.Model):
    id_tipo_insumo = models.AutoField(primary_key=True)
    nombre = models.CharField()
    descripcion = models.CharField()
    estado = models.CharField()

    class Meta:
        managed = False
        db_table = 'tipo_insumo'


class TratamientoMedicamento(models.Model):
    id_tratamiento_medicamento = models.AutoField(primary_key=True)
    id_tratamiento = models.ForeignKey('Tratamientos', models.DO_NOTHING, db_column='id_tratamiento', blank=True, null=True)
    id_medicamentos = models.ForeignKey(Medicamentos, models.DO_NOTHING, db_column='id_medicamentos', blank=True, null=True)
    dosis = models.IntegerField()
    frecuencia = models.CharField()
    via_administracion = models.CharField()
    duracion = models.CharField()
    cantidad_prescrita = models.CharField()
    observaciones = models.CharField()
    estado = models.CharField()

    class Meta:
        managed = False
        db_table = 'tratamiento_medicamento'


class Tratamientos(models.Model):
    id_tratamiento = models.AutoField(primary_key=True)
    id_diagnostico = models.ForeignKey(Diagnosticos, models.DO_NOTHING, db_column='id_diagnostico', blank=True, null=True)
    fecha_inicio = models.TimeField()
    fecha_fin = models.TimeField()
    indicaciones = models.CharField()
    estado = models.CharField()

    class Meta:
        managed = False
        db_table = 'tratamientos'


class Turnos(models.Model):
    id_turno = models.AutoField(primary_key=True)
    hora_inicio = models.TimeField()
    hora_fin = models.TimeField(blank=True, null=True)
    estado = models.BooleanField()
    nombre = models.CharField()
    descripcion = models.CharField()

    class Meta:
        managed = False
        db_table = 'turnos'

class Recomendaciones(models.Model):
    id_recomendacion = models.AutoField(primary_key=True)
    hidratar_piel = models.CharField(blank=True, null=True)
    asistir_alimentacion = models.CharField(blank=True, null=True)
    via_alimentacion = models.CharField(blank=True, null=True)
    prevencion_caidas = models.CharField(blank=True, null=True)
    terapias_fisicas = models.CharField(blank=True, null=True)
    terapia_respiratoria = models.CharField(blank=True, null=True)
    actividad_ocupacional = models.CharField(blank=True, null=True)
    corte_unas = models.CharField(blank=True, null=True)
    corte_cabello = models.CharField(blank=True, null=True)
    higiene_oral = models.CharField(blank=True, null=True)
    id_paciente = models.ForeignKey(
        'Pacientes',
        on_delete=models.CASCADE,
        db_column='id_paciente',
        blank=True,
        null=True
    )
    fecha_registro = models.DateField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'recomendaciones'

class RecuperacionPassword(models.Model):
    id_recuperacion = models.AutoField(primary_key=True)
    codigo = models.CharField()
    fecha_creacion = models.DateTimeField()
    fecha_expiracion = models.DateTimeField()
    usado = models.BooleanField()
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'recuperacion_password'


class CuidadosEnfermeria(models.Model):
    id_cuidado = models.AutoField(primary_key=True)
    bano_paciente = models.CharField(blank=True, null=True)
    peso_talla = models.CharField(blank=True, null=True)
    control_glucemia = models.CharField(blank=True, null=True)
    curaciones = models.CharField(blank=True, null=True)
    liquidos_administrados_eliminados = models.CharField(blank=True, null=True)
    control_deposicion = models.CharField(blank=True, null=True)
    administracion_medicamentos = models.CharField(blank=True, null=True)
    id_paciente = models.ForeignKey(
        'Pacientes',
        on_delete=models.CASCADE,
        db_column='id_paciente',
        blank=True,
        null=True
    )
    fecha_registro = models.DateField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'cuidados_enfermeria'

class Citas(models.Model):
    id_cita = models.CharField(primary_key=True)
    fecha = models.CharField()
    hora = models.CharField()
    lugar = models.CharField()
    motivo = models.CharField()
    estado = models.CharField()
    observaciones = models.CharField()
    fecha_registro = models.CharField()
    id_paciente = models.ForeignKey('Pacientes', models.DO_NOTHING, db_column='id_paciente', blank=True, null=True)
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'citas'

class Habitaciones(models.Model):
    id_habitacion = models.AutoField(primary_key=True)
    nombre = models.CharField()
    numero = models.CharField()
    descripcion = models.CharField(blank=True, null=True)
    estado = models.BooleanField()
    id_sede = models.ForeignKey('Sedes', models.DO_NOTHING, db_column='id_sede', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'habitaciones'

class Camas(models.Model):
    id_cama = models.AutoField(primary_key=True)
    nombre = models.CharField()
    numero = models.CharField()
    estado = models.BooleanField()
    id_habitacion = models.ForeignKey('Habitaciones', models.DO_NOTHING, db_column='id_habitacion')

    class Meta:
        managed = False
        db_table = 'camas'

class FcmTokens(models.Model):
    id_fcm_token = models.AutoField(primary_key=True)
    id_usuario = models.ForeignKey(
        'Usuarios',
        models.CASCADE,
        db_column='id_usuario'
    )
    token = models.TextField(unique=True)
    activo = models.BooleanField(default=True)
    fecha_registro = models.DateTimeField(blank=True, null=True)
    fecha_actualizacion = models.DateTimeField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'fcm_tokens'

class Fundaciones(models.Model):
    id_fundacion = models.AutoField(primary_key=True)
    nombre = models.CharField()
    nit = models.CharField(blank=True, null=True)
    direccion = models.CharField(blank=True, null=True)
    telefono = models.CharField(blank=True, null=True)
    correo = models.CharField(blank=True, null=True)
    estado = models.BooleanField()
    fecha_registro = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'fundaciones'

class Sedes(models.Model):
    id_sede = models.AutoField(primary_key=True)
    nombre = models.CharField()
    direccion = models.CharField(blank=True, null=True)
    telefono = models.CharField(blank=True, null=True)
    estado = models.BooleanField()
    fecha_registro = models.DateTimeField()
    id_fundacion = models.ForeignKey('Fundaciones', models.DO_NOTHING, db_column='id_fundacion', blank=True, null=True)
    longitud = models.FloatField(blank=True, null=True)
    radio_verificacion = models.FloatField(blank=True, null=True)
    latitud = models.FloatField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'sedes'

class Camaras(models.Model):
    id_camara = models.AutoField(primary_key=True)
    nombre = models.CharField()
    ubicacion = models.CharField()
    direccion_stream = models.TextField()
    tipo = models.CharField(blank=True, null=True)
    estado = models.BooleanField(blank=True, null=True)
    fecha_registro = models.DateTimeField(blank=True, null=True)
    id_habitacion = models.ForeignKey('Habitaciones', models.DO_NOTHING, db_column='id_habitacion', blank=True, null=True)
    identificador_dispositivo = models.TextField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'camaras'

class TiposEventoIa(models.Model):
    id_tipo_evento = models.AutoField(primary_key=True)
    nombre = models.CharField()
    descripcion = models.TextField()
    nivel_riesgo = models.CharField()
    estado = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'tipos_evento_ia'

class EventosIa(models.Model):
    id_evento = models.AutoField(primary_key=True)

    confianza = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        blank=True,
        null=True
    )

    fecha_hora = models.DateTimeField()
    estado = models.CharField(max_length=50)

    id_camara = models.ForeignKey(
        'Camaras',
        models.DO_NOTHING,
        db_column='id_camara'
    )

    id_habitacion = models.ForeignKey(
        'Habitaciones',
        models.DO_NOTHING,
        db_column='id_habitacion'
    )

    id_paciente = models.ForeignKey(
        'Pacientes',
        models.DO_NOTHING,
        db_column='id_paciente'
    )

    id_tipo_evento = models.ForeignKey(
        'TiposEventoIa',
        models.DO_NOTHING,
        db_column='id_tipo_evento'
    )

    class Meta:
        managed = False
        db_table = 'eventos_ia'

class EvidenciasIa(models.Model):
    id_evidencia = models.AutoField(primary_key=True)
    tipo = models.CharField()
    url = models.TextField()
    public_id = models.CharField()
    fecha_hora = models.DateTimeField(blank=True, null=True)
    duracion = models.IntegerField(blank=True, null=True)
    id_evento = models.ForeignKey('EventosIa', models.DO_NOTHING, db_column='id_evento', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'evidencias_ia'

class AsignacionHabitacion(models.Model):
    id_asignacion = models.AutoField(primary_key=True)
    fecha_inicio = models.DateTimeField(blank=True, null=True)
    fecha_fin = models.DateTimeField(blank=True, null=True)
    estado = models.BooleanField()
    id_paciente = models.ForeignKey('Pacientes', models.DO_NOTHING, db_column='id_paciente', blank=True, null=True)
    id_habitacion = models.ForeignKey('Habitaciones', models.DO_NOTHING, db_column='id_habitacion', blank=True, null=True)
    id_cama = models.ForeignKey('Camas', models.DO_NOTHING, db_column='id_cama', blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'asignacion_habitacion'

class ControlesPeriodicosBitacora(models.Model):
    id_controles = models.AutoField(primary_key=True)
    id_paciente = models.ForeignKey('Pacientes', models.DO_NOTHING, db_column='id_paciente')
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario')
    id_configuracion = models.ForeignKey('ConfiguracionControlesPeriodicos', models.DO_NOTHING, db_column='id_configuracion')
    peso_talla_estado = models.CharField(max_length=50)
    peso_kg = models.DecimalField(max_digits=5, decimal_places=2, blank=True, null=True)
    talla_cm = models.DecimalField(max_digits=5, decimal_places=2, blank=True, null=True)
    glicemia_estado = models.CharField(max_length=50)
    valor_glicemia = models.DecimalField(max_digits=7, decimal_places=2, blank=True, null=True)
    terapia_fisica_estado = models.CharField(max_length=50)
    terapia_fisica_observaciones = models.TextField(blank=True, null=True)
    terapia_respiratoria_estado = models.CharField(max_length=50)
    terapia_respiratoria_observaciones = models.TextField(blank=True, null=True)
    corte_unas_estado = models.CharField(max_length=50)
    corte_cabello_estado = models.CharField(max_length=50)
    observaciones_generales = models.TextField(blank=True, null=True)
    fecha_control = models.DateTimeField()
    fecha_registro = models.DateTimeField()
    fecha_proximo_control = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'controles_periodicos_bitacora'

class SeguimientoAdministracionMedicamento(models.Model):

    class Estado(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'Pendiente'
        ADMINISTRADO = 'ADMINISTRADO', 'Administrado'
        NO_ADMINISTRADO = 'NO_ADMINISTRADO', 'No administrado'

    id_seguimiento = models.AutoField(
        primary_key=True
    )

    id_formulacion = models.ForeignKey(
        'FormulacionMedicamentos',
        models.DO_NOTHING,
        db_column='id_formulacion'
    )

    fecha_hora_programada = models.DateTimeField()

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices
    )

    motivo_no_administracion = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )

    fecha_hora_registro = models.DateTimeField(
        blank=True,
        null=True
    )

    id_usuario = models.ForeignKey(
        'Usuarios',
        models.DO_NOTHING,
        db_column='id_usuario'
    )

    id_aplicacion = models.ForeignKey(
        'AplicacionMedicamento',
        models.DO_NOTHING,
        db_column='id_aplicacion',
        blank=True,
        null=True
    )

    class Meta:
        managed = False
        db_table = 'seguimiento_administracion_medicamento'

class ConfiguracionControlesPeriodicos(models.Model):
    id_configuracion = models.AutoField(primary_key=True)
    id_paciente = models.OneToOneField('Pacientes', models.DO_NOTHING, db_column='id_paciente')
    intervalo_valor = models.IntegerField()
    intervalo_unidad = models.CharField(max_length=10)
    activo = models.BooleanField()
    id_usuario_admin = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario_admin', blank=True,null=True)
    fecha_creacion = models.DateTimeField()
    fecha_actualizacion = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'configuracion_controles_periodicos'

class ElementosPaciente(models.Model):
    id_elemento = models.AutoField(primary_key=True)
    cantidad = models.IntegerField()
    fecha_ingreso = models.DateTimeField()

    # La fecha de vencimiento solo aplica para medicamentos.
    # Para insumos puede quedar en NULL.
    fecha_vencimiento = models.DateField(
        blank=True,
        null=True
    )

    observaciones = models.CharField(
        blank=True,
        null=True
    )

    estado = models.BooleanField(
        blank=True,
        null=True
    )

    id_paciente = models.ForeignKey(
        'Pacientes',
        models.DO_NOTHING,
        db_column='id_paciente',
        blank=True,
        null=True
    )

    id_medicamentos = models.ForeignKey(
        'Medicamentos',
        models.DO_NOTHING,
        db_column='id_medicamentos',
        blank=True,
        null=True
    )

    id_insumo = models.ForeignKey(
        'Insumos',
        models.DO_NOTHING,
        db_column='id_insumo',
        blank=True,
        null=True
    )

    class Meta:
        managed = False
        db_table = 'elementos_paciente'


class SolicitudCita(models.Model):

    ESTADOS = [
        ('RECIBIDA', 'Recibida'),
        ('VALIDANDO', 'Validando datos'),
        ('VALIDADA', 'Validada'),
        ('PENDIENTE_AUTOMATIZACION', 'Pendiente de automatización'),
        ('EN_PROCESO', 'En proceso'),
        ('CITA_CONFIRMADA', 'Cita confirmada'),
        ('SIN_DISPONIBILIDAD', 'Sin disponibilidad'),
        ('ERROR', 'Error'),
        ('CANCELADA', 'Cancelada'),
    ]

    id_solicitud = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    id_paciente = models.ForeignKey(
        'Pacientes',
        models.DO_NOTHING,
        db_column='id_paciente'
    )

    id_familiar_responsable = models.ForeignKey(
        'FamiliarResponsable',
        models.DO_NOTHING,
        db_column='id_familiar_responsable'
    )

    especialidad = models.CharField(
        max_length=150
    )

    # Información de la cita ya asignada por la EPS.
    numero_cita_eps = models.CharField(
        max_length=100,
        blank=True,
        null=True
    )

    paciente_nombre = models.CharField(
        max_length=200,
        blank=True,
        null=True
    )

    fecha = models.DateField(
        blank=True,
        null=True
    )

    hora = models.TimeField(
        blank=True,
        null=True
    )

    ips = models.CharField(
        max_length=200,
        blank=True,
        null=True
    )

    direccion = models.CharField(
        max_length=250,
        blank=True,
        null=True
    )

    consultorio = models.CharField(
        max_length=100,
        blank=True,
        null=True
    )

    profesional = models.CharField(
        max_length=200,
        blank=True,
        null=True
    )

    tipo_atencion = models.CharField(
        max_length=150,
        blank=True,
        null=True
    )

    motivo = models.TextField(
        blank=True,
        null=True
    )

    fecha_preferida = models.DateField(
        blank=True,
        null=True
    )

    hora_preferida = models.TimeField(
        blank=True,
        null=True
    )

    estado = models.CharField(
        max_length=35,
        choices=ESTADOS,
        default='RECIBIDA'
    )

    observaciones = models.TextField(
        blank=True,
        null=True
    )

    resultado_automatizacion = models.JSONField(
        blank=True,
        null=True
    )

    id_cita = models.ForeignKey(
        'Citas',
        models.SET_NULL,
        db_column='id_cita',
        blank=True,
        null=True
    )

    id_mensaje_whatsapp = models.CharField(
        max_length=255,
        unique=True,
        blank=True,
        null=True
    )

    fecha_creacion = models.DateTimeField()

    fecha_actualizacion = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'solicitud_cita'
        ordering = ['-fecha_creacion']

    def __str__(self):
        return (
            f'Solicitud {self.id_solicitud} - '
            f'{self.especialidad}'
        )

class RecordatorioCita(models.Model):

    ESTADOS = [
        ('PENDIENTE', 'Pendiente'),
        ('EN_PROCESO', 'En proceso'),
        ('ENVIADO', 'Enviado'),
        ('CANCELADO', 'Cancelado'),
        ('ERROR', 'Error'),
    ]

    id_recordatorio = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    id_cita = models.OneToOneField(
        'Citas',
        on_delete=models.DO_NOTHING,
        db_column='id_cita'
    )

    fecha_programada = models.DateTimeField()

    estado = models.CharField(
        max_length=20,
        choices=ESTADOS,
        default='PENDIENTE'
    )

    fecha_envio = models.DateTimeField(
        blank=True,
        null=True
    )

    id_notificacion = models.ForeignKey(
        'Notificaciones',
        on_delete=models.SET_NULL,
        db_column='id_notificacion',
        blank=True,
        null=True
    )

    fecha_creacion = models.DateTimeField(
        default=timezone.now
    )

    ultimo_error = models.TextField(
        blank=True,
        null=True
    )

    fecha_procesamiento = models.DateTimeField(
    blank=True,
    null=True
    )

    intentos = models.PositiveIntegerField(default=0)

    class Meta:
        managed = False
        db_table = 'recordatorio_cita'