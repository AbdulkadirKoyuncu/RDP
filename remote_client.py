import socket
import threading
import time
import sys # sys kütüphanesi kaldırıldı, Tkinter ile halledilecek.
from pynput import mouse, keyboard
from pynput.mouse import Listener as MouseListener
from pynput.keyboard import Listener as KeyboardListener
from PIL import Image, ImageTk
import tkinter as tk
from io import BytesIO

# ----------------- YAPILANDIRMA -----------------
# SERVER_IP kaldırıldı, çünkü kullanıcıdan alacağız.
SERVER_PORT = 50000 
COMMAND_DELIMITER = '\n'
# Sunucunun gerçek ekran çözünürlüğü (remote_server.py ile aynı olmalı)
SERVER_SCREEN_WIDTH = 1920 
SERVER_SCREEN_HEIGHT = 1080 
# ------------------------------------------------

class RemoteClient:
    # __init__ metoduna artık server_ip parametresi gerekiyor
    def __init__(self, root, server_ip):
        self.is_connected = False
        self.root = root
        self.server_ip = server_ip # IP adresini sakla
        self.original_image = None  
        self.scale_ratio = 1.0     
        self.x_offset = 0          
        self.y_offset = 0          
        self.last_move_time = time.time()
        self.move_throttle = 0.01

        self.client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        
        try:
            # server_ip parametresini bağlantıda kullan
            self.client_socket.connect((self.server_ip, SERVER_PORT))
            self.is_connected = True
            print(f"Sunucuya bağlandı: {self.server_ip}:{SERVER_PORT}")
        except ConnectionRefusedError:
            print(f"HATA: Sunucuya bağlanılamadı ({self.server_ip}:{SERVER_PORT}). Sunucu çalışıyor mu?")
            # Hata durumunda ana pencereyi kapat
            self.root.after(100, self.root.quit) 
            return
        except socket.gaierror:
            print(f"HATA: Geçersiz IP adresi formatı: {self.server_ip}")
            self.root.after(100, self.root.quit)
            return

        self.canvas = tk.Canvas(root, bg="black")
        self.canvas.pack(fill=tk.BOTH, expand=True) 
        self.img_ref = None 
        self.image_item = self.canvas.create_image(0, 0, anchor=tk.NW) 
        
        self.root.bind('<Configure>', self.handle_resize) 
        
        # Fare Kitleme Mekanizması
        self.root.bind('<Enter>', self.lock_mouse) 
        self.root.bind('<Leave>', self.unlock_mouse) 
        self.root.bind('<Button-1>', lambda e: self.root.focus_set())
        
        threading.Thread(target=self.receive_screen_stream, daemon=True).start()
        self.start_input_listeners()
        
    # --- Fare Kitleme ve Ağ Fonksiyonları (Önceki Koddan Aynı) ---
    def lock_mouse(self, event=None):
        self.root.config(cursor="none")
        self.root.focus_set()

    def unlock_mouse(self, event=None):
        self.root.config(cursor="")
        
    def send_command(self, command, check_throttle=False): 
        if not self.is_connected: return 
        if check_throttle:
            current_time = time.time()
            if current_time - self.last_move_time < self.move_throttle: return
            self.last_move_time = current_time
        try:
            full_command = (command + COMMAND_DELIMITER).encode('utf-8')
            self.client_socket.sendall(full_command)
        except Exception as e:
            self.terminate_client()
            
    def terminate_client(self):
        if self.is_connected:
            self.is_connected = False
            try:
                self.client_socket.close()
            except: pass 
        if self.root:
            self.root.quit()
            
    # --- Yeniden Boyutlandırma ve Ölçekleme Fonksiyonları (Önceki Koddan Aynı) ---
    def handle_resize(self, event=None):
        if self.original_image is None: return
        canvas_width = self.canvas.winfo_width()
        canvas_height = self.canvas.winfo_height()
        if canvas_width <= 1 or canvas_height <= 1: return
        img_w, img_h = self.original_image.size
        w_ratio = canvas_width / img_w
        h_ratio = canvas_height / img_h
        self.scale_ratio = min(w_ratio, h_ratio) 
        new_width = int(img_w * self.scale_ratio)
        new_height = int(img_h * self.scale_ratio)
        if new_width > 0 and new_height > 0:
            resized_image = self.original_image.resize((new_width, new_height), Image.Resampling.LANCZOS)
            self.img_ref = ImageTk.PhotoImage(resized_image)
            self.x_offset = (canvas_width - new_width) // 2
            self.y_offset = (canvas_height - new_height) // 2
            self.canvas.coords(self.image_item, self.x_offset, self.y_offset)
            self.canvas.itemconfig(self.image_item, image=self.img_ref)
            
    def scale_mouse_coordinates(self, x_local, y_local):
        if self.original_image is None: return 0, 0
        canvas_x = x_local - self.root.winfo_rootx()
        canvas_y = y_local - self.root.winfo_rooty()
        img_relative_x = canvas_x - self.x_offset
        img_relative_y = canvas_y - self.y_offset
        scaled_x = int(img_relative_x / self.scale_ratio)
        scaled_y = int(img_relative_y / self.scale_ratio)
        scaled_x = max(0, min(scaled_x, SERVER_SCREEN_WIDTH - 1))
        scaled_y = max(0, min(scaled_y, SERVER_SCREEN_HEIGHT - 1))
        return scaled_x, scaled_y
    
    def on_move(self, x, y):
        scaled_x, scaled_y = self.scale_mouse_coordinates(x, y)
        self.send_command(f"mouse:move:{scaled_x}:{scaled_y}", check_throttle=True)

    def on_click(self, x, y, button, pressed):
        if pressed:
            scaled_x, scaled_y = self.scale_mouse_coordinates(x, y)
            btn = 'left' if button == mouse.Button.left else 'right'
            self.send_command(f"mouse:click:{scaled_x}:{scaled_y}:{btn}")
            
    def on_press(self, key):
        try:
            char = key.char
        except AttributeError:
            char = str(key).split('.')[-1] 
        self.send_command(f"key:press:{char}")

    def on_release(self, key):
        pass

    def start_input_listeners(self):
        self.mouse_listener = MouseListener(on_click=self.on_click, on_move=self.on_move)
        self.mouse_listener.daemon = True
        self.mouse_listener.start()
        
        self.keyboard_listener = KeyboardListener(on_press=self.on_press, on_release=self.on_release)
        self.keyboard_listener.daemon = True
        self.keyboard_listener.start()

    def receive_screen_stream(self):
        try:
            while self.is_connected:
                raw_size = self.client_socket.recv(4)
                if not raw_size: break
                image_size = int.from_bytes(raw_size, byteorder='big')
                img_bytes = b''
                while len(img_bytes) < image_size:
                    chunk = self.client_socket.recv(image_size - len(img_bytes))
                    if not chunk: raise ConnectionResetError("Bağlantı kesildi.")
                    img_bytes += chunk
                
                self.original_image = Image.open(BytesIO(img_bytes))
                self.root.after(0, self.handle_resize) 

        except Exception as e:
            pass
        finally:
            self.terminate_client()


# ------------------- UYGULAMA BAŞLANGIÇ MANTIĞI -------------------

def start_client_app(ip_address):
    """Ana Tkinter uygulamasını başlatır."""
    root = tk.Tk()
    root.title(f"Uzaktan Erişim İstemcisi - Bağlanılıyor: {ip_address}")
    app = RemoteClient(root, ip_address) 
    # Eğer bağlantı başarısız olursa, RemoteClient __init__ içinde root.quit() çağrılır.
    root.mainloop()

def ask_for_ip():
    """Kullanıcıdan IP adresi girmesini isteyen pencereyi oluşturur."""
    ip_root = tk.Tk()
    ip_root.title("IP Adresini Girin")
    
    # Giriş merkezleme için çerçeve
    frame = tk.Frame(ip_root, padx=10, pady=10)
    frame.pack(expand=True)
    
    tk.Label(frame, text="Sunucu IP Adresi:").pack(pady=5)
    
    ip_entry = tk.Entry(frame, width=25)
    # Varsayılan değeri kolaylık için ayarlayabilirsiniz
    ip_entry.insert(0, "192.168.1.100") 
    ip_entry.pack(pady=5)
    ip_entry.focus_set() # Başlangıçta odaklan

    def connect():
        ip = ip_entry.get().strip()
        # Basit IP formatı kontrolü
        if not ip or ip.count('.') != 3:
            tk.messagebox.showerror("Hata", "Geçerli bir IP adresi girin.")
            return

        ip_root.destroy() # IP penceresini kapat
        start_client_app(ip) # Ana uygulamayı başlat

    # Enter tuşu ile de bağlantı kurma
    ip_root.bind('<Return>', lambda event: connect())

    tk.Button(frame, text="Bağlan", command=connect).pack(pady=10)
    
    # Pencerenin ekranın ortasında açılmasını sağlayın
    ip_root.update_idletasks()
    width = ip_root.winfo_width()
    height = ip_root.winfo_height()
    x = (ip_root.winfo_screenwidth() // 2) - (width // 2)
    y = (ip_root.winfo_screenheight() // 2) - (height // 2)
    ip_root.geometry('{}x{}+{}+{}'.format(width, height, x, y))

    ip_root.mainloop()

if __name__ == "__main__":
    ask_for_ip()