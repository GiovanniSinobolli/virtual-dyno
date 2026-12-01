import obd

obd.logger.setLevel(obd.logging.DEBUG)

conn = obd.OBD("socket://127.0.0.1:35000", baudrate=38400, fast=False)
print("Status:", conn.status())

for cmd in (obd.commands.RPM, obd.commands.SPEED, obd.commands.COOLANT_TEMP):
    response = conn.query(cmd)
    print(cmd.name, "=", response.value)

conn.close()