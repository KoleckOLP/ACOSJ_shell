import time
from smartcard.Exceptions import CardRequestTimeoutException, NoCardException
from smartcard.scard import SCARD_E_NO_SMARTCARD, SCARD_E_READER_UNAVAILABLE
from smartcard.System import readers
from smartcard.util import toHexString
from smartcard.ATR import ATR

COMMAND_HEADERS = {
	"cmd": "00110000",          # INS 0x11, P1=0x00, P2=0x00
	"counter_add": "001201",    # INS 0x12, P1=0x01 (P2 is value)
	"counter_sub": "001202",    # INS 0x12, P1=0x02 (P2 is value)
	"echo": "00130000"           # INS 0x13, P1=0x00, P2=0x00
}

STORED_COMMANDS = {
	"select_helloapplet": "00A404000AF06B6F6C657100000001",
	"hello": "0010000000",
	"cmd_ping": "cmd=ping",
	"cmd_free": "cmd=free",
	"counter_add=": "counter_add=",
	"counter_sub=": "counter_sub=",
	"counter_show": "0012030000",
	"counter_reset": "0012040000",
	"echo=\"\"": "echo=\"\""
}

APPLET_LOOKUP = {
	"F06B6F6C657100000001": "helloapplet"
}

def get_card_connection(timeout=30):
	prompted_reader_wait = False
	prompted_card_wait = False
	start_time = time.time()

	while time.time() - start_time < timeout:
		readers_list = readers()

		if not readers_list:
			if not prompted_reader_wait:
				print("[!] No smart card readers found! Please connect a reader...")
				prompted_reader_wait = True
			time.sleep(1)
			continue

		reader = readers_list[0]

		try:
			connection = reader.createConnection()
			connection.connect()
			print(f"Reader: {reader}")
			return connection, reader
		except (NoCardException, CardRequestTimeoutException):
			if not prompted_card_wait:
				print(f"Reader: {reader}")
				print("[!] No card detected. Please place or insert your Java Card...")
				prompted_card_wait = True
			time.sleep(1)
		except Exception as e:
			if hasattr(e, "hresult") and e.hresult in (SCARD_E_NO_SMARTCARD, SCARD_E_READER_UNAVAILABLE):
				if not prompted_card_wait:
					print(f"Reader: {reader}")
					print("[!] No card detected. Please place or insert your Java Card...")
					prompted_card_wait = True
				time.sleep(1)
			else:
				print(f"Connection error: {e}")
				time.sleep(1)

	print("\nTimed out waiting for card connection.")
	return None, None

def is_printable_ascii(data_bytes):
	if not data_bytes:
		return False
	for b in data_bytes:
		if not (32 <= b <= 126 or b in (9, 10, 13)):
			return False
	return True

def pad_apdu_for_t0_t1(hex_str):
	raw_bytes = bytes.fromhex(hex_str)
	
	if len(raw_bytes) == 3:
		raw_bytes += b'\x00\x00'
	elif len(raw_bytes) == 4:
		raw_bytes += b'\x00'
		
	return raw_bytes

def parse_input_to_apdu(user_input):
	hex_apdu = user_input.strip()

	if hex_apdu.lower() in STORED_COMMANDS:
		hex_apdu = STORED_COMMANDS[hex_apdu.lower()]

	if "=" in hex_apdu:
		key, val = hex_apdu.split("=", 1)
		key = key.strip().lower()

		if key in COMMAND_HEADERS:
			header_hex = COMMAND_HEADERS[key]

			if key in ("counter_add", "counter_sub") and val != "":
				try:
					# Value goes directly into P2, then add Le=0x00 -> 00 12 01 <val> 00
					num_byte = int(val.replace(" ", ""), 16) & 0xFF
					return bytes.fromhex(header_hex) + bytes([num_byte, 0x00])
				except ValueError:
					print("Err: Yeah bro numbers, learn them.")
					return None
			else:
				str_text = val.strip()
				if (str_text.startswith('"') and str_text.endswith('"')) or \
				   (str_text.startswith("'") and str_text.endswith("'")):
					str_text = str_text[1:-1]

				text_bytes = str_text.encode('ascii')
				header_bytes = bytes.fromhex(header_hex)
				return header_bytes + bytes([len(text_bytes)]) + text_bytes

	return pad_apdu_for_t0_t1(hex_apdu)

def print_help():
	print("\n=== Available Commands & Presets ===")
	print("  status            - Displays current context")
	print("  ?                 - Shows this help menu")
	print("\n  Stored Presets:")
	for key, val in STORED_COMMANDS.items():
		print(f"    {key:<20} -> {val}")
	print("\n  Dynamic Interpreted Patterns:")
	print("    cmd=<text>        - e.g. cmd=ping, cmd=free")
	print("    counter_add=<hex> - e.g. counter_add=10 (sends 00 12 01 10 00)")
	print("    counter_sub=<hex> - e.g. counter_sub=05 (sends 00 12 02 05 00)")
	print("    echo=\"<text>\"     - e.g. echo=\"hello card\"")
	print("    <RAW_HEX>         - e.g. 0010000000 or 00A404000AF06B6F6C657100000001\n")

def transmit_apdu(connection, apdu_bytes, orig_cmd_hex=None):
	if orig_cmd_hex is None:
		orig_cmd_hex = apdu_bytes.hex().lower()

	print(f">> {toHexString(list(apdu_bytes))}")
	response_data, sw1, sw2 = connection.transmit(list(apdu_bytes))
	sw_hex = f"{sw1:02X}{sw2:02X}"

	if response_data:
		if orig_cmd_hex == "001100000466726565" and len(response_data) >= 4:
			free_eeprom = (response_data[0] << 8) | response_data[1]
			free_ram = (response_data[2] << 8) | response_data[3]
			free_eeprom_str = ">= 32767 B" if free_eeprom == 32767 else f"{free_eeprom} B"
			print(f"<< free EEPROM: {free_eeprom_str}, free RAM: {free_ram} B | SW: {sw_hex}")
		elif is_printable_ascii(response_data):
			text_data = bytes(response_data).decode('ascii')
			print(f"<< {text_data} | SW: {sw_hex}")
		else:
			print(f"<< {toHexString(response_data)} | SW: {sw_hex}")
	else:
		print(f"<< SW: {sw_hex}")

	if sw1 == 0x61:
		get_response = bytes([0x00, 0xC0, 0x00, 0x00, sw2])
		return transmit_apdu(connection, get_response, orig_cmd_hex=orig_cmd_hex)

	if sw1 == 0x6C:
		new_apdu = list(apdu_bytes)
		if len(new_apdu) == 4:
			new_apdu.append(sw2)
		else:
			new_apdu[-1] = sw2
		return transmit_apdu(connection, bytes(new_apdu), orig_cmd_hex=orig_cmd_hex)

	print()
	return response_data, sw1, sw2

# --- Execution Entry Point ---
connection, reader = get_card_connection(timeout=60)
if not connection:
	exit()

atr_bytes = connection.getATR()
historical = ATR(atr_bytes).getHistoricalBytes()
historical_text = "".join(chr(b) for b in historical if 32 <= b <= 126)

if "ACOSJ" in historical_text:
	print(f"Card: {historical_text[historical_text.find('ACOSJ'):]}\n")
else:
	print(f"ATR: {toHexString(atr_bytes)}\n")

current_context = "none"

while True:
	try:
		line = input(f"apdu({current_context}): ").strip()
		if not line:
			continue

		if line == "?":
			print_help()
			continue

		if line.lower() == "status":
			print(f"-> Currently active context: {current_context}")
			continue

		apdu_bytes = parse_input_to_apdu(line)
		if not apdu_bytes:
			continue

		if len(apdu_bytes) >= 5 and apdu_bytes[1] == 0xA4 and apdu_bytes[2] == 0x04:
			lc = apdu_bytes[4]
			if len(apdu_bytes) >= 5 + lc:
				aid_bytes = apdu_bytes[5:5+lc]
				aid_hex = aid_bytes.hex().upper()

				if aid_hex in APPLET_LOOKUP:
					current_context = APPLET_LOOKUP[aid_hex]
				elif is_printable_ascii(aid_bytes):
					current_context = aid_bytes.decode('ascii')
				else:
					current_context = aid_hex

		transmit_apdu(connection, apdu_bytes)

	except ValueError:
		print("Invalid hex APDU format.")
	except KeyboardInterrupt:
		print("\nExited.")
		break
