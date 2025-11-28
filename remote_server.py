import socket
import threading
import time
from mss import mss
from pynput.mouse import Controller as MouseController, Button
from pynput.keyboard import Controller as KeyboardController, Key
from PIL import Image, ImageDraw # ImageDraw zaten var, gerekliyse Image de.
from io import BytesIO

# ----------------- YAPILANDIRMA -----------------
HOST = '0.0.0.0'      
PORT = 50000          
SCREEN_AREA = {'top': 0, 'left': 0, 'width': 1920, 'height': 1080} 
COMMAND_DELIMITER = '\n' 
# ------------------------------------------------

mouse = MouseController()
keyboard = KeyboardController()

# KRİTİK: Fare pozisyonunu thread'ler arasında paylaşmak için global değişken
last_mouse_x = 0
last_mouse_y = 0

def handle_input(conn):
    """İstemciden gelen fare/klavye girdilerini işler. (Mutlak Pozisyon)"""
    global last_mouse_x, last_mouse_y # <<< GLOBAL TANIMLAMA

    print("Girdi İşleme Başlatıldı.")
    buffer = ""
    
    try:
        while True:
            chunk = conn.recv(1024).decode('utf-8')
            if not chunk: break
            
            buffer += chunk
            
            if COMMAND_DELIMITER in buffer:
                commands = buffer.split(COMMAND_DELIMITER)
                buffer = commands.pop() 
                
                for command in commands:
                    if not command: continue
                    parts = command.strip().split(':')

                    if parts[0] == 'mouse':
                        action = parts[1]
                        x, y = int(parts[2]), int(parts[3]) 
                        
                        # Pozisyonu Güncelle  
                        last_mouse_x = x
                        last_mouse_y = y
                        
                        if action == 'move':
                            mouse.position = (x, y) 
                        elif action == 'click':
                            mouse.position = (x, y) 
                            btn = parts[4]
                            button = Button.left if btn == 'left' else Button.right
                            mouse.click(button)

                    elif parts[0] == 'key':
                        action = parts[1]
                        key_name = parts[2] 
                        key_to_press = None
                        if len(key_name) == 1:
                            key_to_press = key_name
                        else:
                            try:
                                key_to_press = getattr(Key, key_name)
                            except AttributeError:
                                continue
                                
                        if key_to_press and action == 'press':
                            keyboard.press(key_to_press)
                            keyboard.release(key_to_press)
                        
    except Exception as e:
        print(f"Girdi işleme hatası: {e}")
    finally:
        conn.close()
        print("Girdi İşleme Sonlandı.")


def screen_stream(conn):
    """Ekran görüntüsünü yakalar ve istemciye yayınlar. (Mouse Marker GÜNCELLENDİ)"""
    sct = mss()
    print("Ekran Yayını Başlatıldı.")

    try:
        while True:
            sct_img = sct.grab(SCREEN_AREA)
            img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
            
            draw = ImageDraw.Draw(img)
            
            # --- MEVCUT KIRMIZI KARE (Daha Belirgin Hali) ---
            # x1, y1 = last_mouse_x - 7, last_mouse_y - 7  # Daha büyük kare
            # x2, y2 = last_mouse_x + 7, last_mouse_y + 7
            # draw.rectangle([x1, y1, x2, y2], fill="red", outline="white", width=2) # Beyaz çerçeve ekle
            
            # --- ALTERNATİF 1: KÜÇÜK OK İMLECİ ŞEKLİ ---
            # Üçgen (ok) şeklinde imleç çizimi
            # Daha belirgin olması için boyutu ayarla
            cursor_size = 18 
            points = [
                (last_mouse_x, last_mouse_y),                                    # Uç nokta
                (last_mouse_x, last_mouse_y + cursor_size),                      # Aşağı
                (last_mouse_x + cursor_size // 3, last_mouse_y + cursor_size - cursor_size // 5),  # İç köşe
                (last_mouse_x + cursor_size // 2, last_mouse_y + cursor_size // 2),  # Ortadaki dış köşe
                (last_mouse_x + cursor_size, last_mouse_y + cursor_size // 3)   # Sağdaki dış köşe
            ]
            draw.polygon(points, fill="white", outline="black", width=1) # Beyaz dolgu, siyah çerçeve

            # --- ALTERNATİF 2: Daha belirgin bir daire (ok istemiyorsanız) ---
            # draw.ellipse((last_mouse_x - 10, last_mouse_y - 10, last_mouse_x + 10, last_mouse_y + 10), 
            #              fill="yellow", outline="red", width=2)
            
            del draw
            
            output = BytesIO() 
            img.save(output, format='jpeg', quality=80) 
            img_bytes = output.getvalue() 

            size_bytes = len(img_bytes).to_bytes(4, byteorder='big')
            conn.sendall(size_bytes)
            conn.sendall(img_bytes)

            time.sleep(0.03) 
            
    except Exception as e:
        print(f"Ekran yayınlama hatası: {e}")
    finally:
        conn.close()
        print("Ekran Yayını Sonlandı.")


def start_server():
    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1) 
    server_socket.bind((HOST, PORT))
    server_socket.listen(5)
    print(f"Sunucu {HOST}:{PORT} adresinde dinliyor...")

    while True:
        try:
            conn, addr = server_socket.accept()
            print(f"Bağlantı kabul edildi: {addr}")
            
            threading.Thread(target=handle_input, args=(conn,)).start()
            threading.Thread(target=screen_stream, args=(conn,)).start()
        except KeyboardInterrupt:
            print("\nSunucu kapatılıyor.")
            break
        except Exception as e:
            print(f"Sunucu hatası: {e}")
            break

if __name__ == "__main__":
    start_server()