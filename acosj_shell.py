import time
from smartcard.Exceptions import CardRequestTimeoutException, NoCardException
from smartcard.scard import SCARD_E_NO_SMARTCARD, SCARD_E_READER_UNAVAILABLE
from smartcard.System import readers
from smartcard.util import toHexString
from smartcard.ATR import ATR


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
                print("[!] No card detected. Please place or insert your Java Card on/in the reader...")
                prompted_card_wait = True
            time.sleep(1)
        except Exception as e:
            # Catch low-level PC/SC status codes when card is missing
            if hasattr(e, "hresult") and e.hresult in (SCARD_E_NO_SMARTCARD, SCARD_E_READER_UNAVAILABLE):
                if not prompted_card_wait:
                    print(f"Reader: {reader}")
                    print("[!] No card detected. Please place or insert your Java Card on/in the reader...")
                    prompted_card_wait = True
                time.sleep(1)
            else:
                print(f"Connection error: {e}")
                time.sleep(1)

    print("\nTimed out waiting for card connection.")
    return None, None


connection, reader = get_card_connection(timeout=60)

if not connection:
    exit()


def data_display(data):
    if not data:
        return ("", data)
    try:
        text = bytes(data).decode('ascii')
        # Ensure EVERY character is in the printable ASCII range (space 0x20 to ~ 0x7E)
        if all(0x20 <= ord(c) <= 0x7E for c in text):
            return (text, data)
        else:
            return ("", data) # Force fall-through to hex printing!
    except UnicodeDecodeError:
        return ("", data)


atr_bytes = connection.getATR()

# 1. Try historical bytes first (works cleanly for contactless & contact)
historical = ATR(atr_bytes).getHistoricalBytes()
historical_text = "".join(chr(b) for b in historical if 32 <= b <= 126)

# 2. Decode full ATR text as a fallback (your old logic)
atr_text, atr_data = data_display(atr_bytes)
clean_full_text = "".join(c for c in atr_text if c.isprintable()) if atr_text else ""

if "ACOSJ" in historical_text:
    clean_text = historical_text[historical_text.find("ACOSJ"):]
    print(f"Card: {clean_text}\n")
elif "ACOSJ" in clean_full_text:
    clean_text = clean_full_text[clean_full_text.find("ACOSJ"):]
    print(f"Card: {clean_text}\n")
else:
    print(f"ATR: {toHexString(atr_bytes)}\n")


def decode_command(last_cmd):
    if len(last_cmd) > 4 and last_cmd[1] == 0x11:
        size = last_cmd[4]
        cmd = last_cmd[5 : 5 + size]
        return cmd.decode('ascii')
    return None


def transmit_apdu(apdu):
    print(f">> {toHexString(apdu)}")
    response_data, sw1, sw2 = connection.transmit(apdu)
    
    # Process and print the response for THIS transmission step right away
    text, data = data_display(response_data)

    #print(text, data, response_data)
    
    if data:
        if text:
            print(f"<< {text} | SW: {sw1:02X}{sw2:02X}\n")
        else:
            if last_cmd == "free":
                free_EEPROM = (data[0] * 256) + data[1]
                free_RAM = (data[2] * 256) + data[3]
                free_EEPROM_str = ">= 32767 B" if free_EEPROM == 32767 else f"{free_EEPROM} B"
                print(f"free EEPROM: {free_EEPROM_str}, free RAM: {free_RAM} B | SW: {sw1:02X}{sw2:02X}\n")
            else:
                print(f"<< SW: {sw1:02X}{sw2:02X}\n")
                print(f"<< {toHexString(data)} | SW: {sw1:02X}{sw2:02X}\n")
    else:
        print(f"<< SW: {sw1:02X}{sw2:02X}\n")

    # 6C XX = retry with the Le supplied by the card
    if sw1 == 0x6C:
        apdu[-1] = sw2
        return transmit_apdu(apdu)

    # 61 XX = GET RESPONSE
    if sw1 == 0x61:
        get_response = [0x00, 0xC0, 0x00, 0x00, sw2]
        return transmit_apdu(get_response)
        
    return data, sw1, sw2

APPLET_LOOKUP = {
    "F06B6F6C657100000001": "helloapplet", # ".koleq...1"
}

STORED_COMMANDS = {
    "select_helloapplet": "00A404000AF06B6F6C65710000000100",
    "cmd_hello": "0010000000",
    "cmd_ping": "001100000470696E67",
    "cmd_free": "001100000466726565",
    "cmd_echo": "00130000"
}

current_context = "none"
last_cmd = ""

# Main interactive loop
while True:
    try:
        line = input(f"apdu({current_context}): ").strip()
        if not line:
            continue
            
        if line.lower() == "status":
            print(f"-> Currently active context: {current_context}")
            continue

        # 1. Parameterized command: cmd_echo="text"
        if "=" in line and line.split("=", 1)[0].lower() in STORED_COMMANDS:
            cmd_key, raw_val = line.split("=", 1)
            cmd_key = cmd_key.strip().lower()

            raw_val = raw_val.strip()
            if (raw_val.startswith('"') and raw_val.endswith('"')) or (raw_val.startswith("'") and raw_val.endswith("'")):
                text_to_send = raw_val[1:-1]
            else:
                text_to_send = raw_val

            prefix_hex = STORED_COMMANDS[cmd_key]
            prefix_bytes = bytes.fromhex(prefix_hex)
            
            payload_bytes = text_to_send.encode('ascii')
            payload_len = len(payload_bytes)

            apdu_bytes = prefix_bytes + bytes([payload_len]) + payload_bytes
            last_cmd = text_to_send

        # 2. Stored alias: select_helloapplet, cmd_ping, etc.
        elif line.lower() in STORED_COMMANDS:
            hex_str = STORED_COMMANDS[line.lower()]
            apdu_bytes = bytes.fromhex(hex_str)
            last_cmd = decode_command(apdu_bytes)

        # 3. Direct raw hex entry: 0010000000
        else:
            apdu_bytes = bytes.fromhex(line)
            last_cmd = decode_command(apdu_bytes)
        
        # Catch ANY select command (INS = A4, P1 = 04 is select by name/AID)
        if len(apdu_bytes) >= 5 and apdu_bytes[1] == 0xA4 and apdu_bytes[2] == 0x04:
            lc = apdu_bytes[4]
            if len(apdu_bytes) >= 5 + lc:
                aid_bytes = apdu_bytes[5:5+lc]
                aid_hex = aid_bytes.hex().upper()
                
                # 1. Check lookup table
                if aid_hex in APPLET_LOOKUP:
                    current_context = APPLET_LOOKUP[aid_hex]
                else:
                    # 2. Fallback to readable ASCII decode or raw hex
                    aid_text, _ = data_display(list(aid_bytes))
                    clean_aid_text = "".join(c for c in aid_text if c.isprintable())
                    
                    if clean_aid_text and len(clean_aid_text) >= 3:
                        current_context = clean_aid_text
                    else:
                        current_context = aid_hex

        apdu = list(apdu_bytes)
        data, sw1, sw2 = transmit_apdu(apdu)

    except ValueError:
        print("Invalid hex APDU")
    except KeyboardInterrupt:
        print("Exitted with ctrl+c")
        break
    

# 1. Select NXP Admin / Identification Applet
# send_apdu("00A404000DA0000003965454000000010101")

# 2. Query CPLC Data (Card Production Life Cycle)
# send_apdu("00CA9F7F00")

# 3. Query Identification / Version info
# send_apdu("00CA00FE00")

# select helloApplet
# 00A40400 0A F06B6F6C657100000001 00

# send hello
# 0010000000

# send 11 as command of size 4 ping
# 00110000 04 70696E67

# get response
# 00C0000004
