import socket
import threading
import json
import tkinter as tk
from tkinter import ttk, messagebox
from game_data import HOST, PORT

class GameClient:
    def __init__(self, root):
        self.root = root
        self.root.title("Client - Game Tebak-Tebakan")
        self.root.geometry("900x600")
        
        # Style
        self.style = ttk.Style()
        self.style.theme_use('clam')
        self.style.configure("TButton", font=("Arial", 11, "bold"))
        
        # Network Variables
        self.sock = None
        self.connected = False
        self.username = ""
        self.timer_job = None # Untuk menyimpan task hitung mundur
        
        # --- INIT UI ---
        # Kita menggunakan manager Pack/Place, jadi kita buat container utama
        self.container = tk.Frame(root)
        self.container.pack(fill="both", expand=True)

        self.setup_login_screen()
        self.setup_game_screen()
        self.setup_podium_screen() # <--- TAMBAHKAN INI
        
        # Mulai di layar login
        self.show_login()

    def show_login(self):
        """Menampilkan layar login, menyembunyikan game"""
        self.frame_game.pack_forget()
        # PERBAIKAN: Sembunyikan juga frame podium jika ada
        if hasattr(self, 'frame_podium'):
            self.frame_podium.pack_forget()
        self.frame_login.pack(fill="both", expand=True)

    def show_game(self):
        """Menampilkan layar game, menyembunyikan login"""
        self.frame_login.pack_forget()
        self.frame_game.pack(fill="both", expand=True)

    def setup_login_screen(self):
        self.frame_login = tk.Frame(self.container, bg="#2c3e50")
        
        # Card Login di tengah
        box = tk.Frame(self.frame_login, bg="white", padx=30, pady=40, relief=tk.RAISED, bd=0)
        box.place(relx=0.5, rely=0.5, anchor="center")
        
        tk.Label(box, text="🎮 GAME QUIZ", font=("Segoe UI", 24, "bold"), bg="white", fg="#2c3e50").pack(pady=(0, 10))
        tk.Label(box, text="Masukkan Username:", bg="white", font=("Arial", 10)).pack(anchor="w")
        
        self.entry_user = ttk.Entry(box, font=("Arial", 14), width=20)
        self.entry_user.pack(fill="x", pady=5)
        self.entry_user.bind('<Return>', lambda e: self.connect_to_server())
        
        btn = tk.Button(box, text="GABUNG SEKARANG", bg="#27ae60", fg="white", font=("Arial", 12, "bold"), relief="flat", command=self.connect_to_server)
        btn.pack(fill="x", pady=20)

    def setup_game_screen(self):
        self.frame_game = tk.Frame(self.container, bg="#ecf0f1")
        
        # --- LAYOUT: KIRI (GAMEPLAY 70%) | KANAN (LEADERBOARD 30%) ---
        
        # 1. SIDEBAR KANAN (LEADERBOARD)
        # Kita buat dulu frame kanannya
        self.frame_sidebar = tk.Frame(self.frame_game, bg="#34495e", width=250)
        self.frame_sidebar.pack(side=tk.RIGHT, fill="y")
        self.frame_sidebar.pack_propagate(False) # Agar lebar tetap fixed

        tk.Label(self.frame_sidebar, text="🏆 KLASEMEN", font=("Segoe UI", 14, "bold"), bg="#34495e", fg="#f1c40f").pack(pady=15)
        
        # Container Scrollable untuk Leaderboard Cards
        self.canvas_lb = tk.Canvas(self.frame_sidebar, bg="#34495e", highlightthickness=0)
        self.scroll_lb = ttk.Scrollbar(self.frame_sidebar, orient="vertical", command=self.canvas_lb.yview)
        self.frame_lb_content = tk.Frame(self.canvas_lb, bg="#34495e")

        self.frame_lb_content.bind("<Configure>", lambda e: self.canvas_lb.configure(scrollregion=self.canvas_lb.bbox("all")))
        self.canvas_lb.create_window((0, 0), window=self.frame_lb_content, anchor="nw", width=250) # Width disesuaikan
        self.canvas_lb.configure(yscrollcommand=self.scroll_lb.set)

        self.canvas_lb.pack(side="left", fill="both", expand=True, padx=5)
        self.scroll_lb.pack(side="right", fill="y")

        # 2. AREA UTAMA (GAMEPLAY)
        self.frame_main = tk.Frame(self.frame_game, bg="#ecf0f1", padx=20, pady=20)
        self.frame_main.pack(side=tk.LEFT, fill="both", expand=True)

        # Header: Info & Timer
        f_header = tk.Frame(self.frame_main, bg="#ecf0f1")
        f_header.pack(fill="x", pady=(0, 20))
        
        self.lbl_my_name = tk.Label(f_header, text="Player", font=("Arial", 12), bg="#ecf0f1", fg="#7f8c8d")
        self.lbl_my_name.pack(side=tk.LEFT)
        
        self.lbl_my_score = tk.Label(f_header, text="Poin: 0", font=("Arial", 16, "bold"), bg="#ecf0f1", fg="#2980b9")
        self.lbl_my_score.pack(side=tk.LEFT, padx=20)

        # Timer (Lingkaran / Teks Besar)
        self.lbl_timer = tk.Label(f_header, text="--", font=("Impact", 20), bg="#ecf0f1", fg="#e74c3c")
        self.lbl_timer.pack(side=tk.RIGHT)
        tk.Label(f_header, text="Waktu:", font=("Arial", 10), bg="#ecf0f1").pack(side=tk.RIGHT, padx=5)

        # Kotak Soal
        self.frame_soal = tk.Frame(self.frame_main, bg="white", padx=20, pady=40, relief=tk.RAISED, bd=1)
        self.frame_soal.pack(fill="both", expand=True, pady=10)
        
        self.lbl_question = tk.Label(self.frame_soal, text="Menunggu Host memulai...", font=("Segoe UI", 20), wraplength=550, justify="center", bg="white")
        self.lbl_question.pack(expand=True)
        
        self.lbl_feedback = tk.Label(self.frame_soal, text="", font=("Arial", 14, "bold"), bg="white")
        self.lbl_feedback.pack(pady=10)

        # Area Input
        f_input = tk.Frame(self.frame_main, bg="#ecf0f1", pady=20)
        f_input.pack(fill="x", side=tk.BOTTOM)
        
        self.entry_answer = ttk.Entry(f_input, font=("Arial", 14))
        self.entry_answer.pack(side=tk.LEFT, fill="x", expand=True, padx=(0, 10))
        self.entry_answer.bind('<Return>', lambda e: self.send_answer())
        
        self.btn_send = tk.Button(f_input, text="JAWAB", bg="#2980b9", fg="white", width=15, command=self.send_answer)
        self.btn_send.pack(side=tk.RIGHT)

    # --- NETWORK LOGIC ---

    def connect_to_server(self):
        user = self.entry_user.get().strip()
        if not user:
            messagebox.showwarning("Peringatan", "Username harus diisi!")
            return
        
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(5) # Timeout koneksi awal
            self.sock.connect((HOST, PORT))
            self.sock.settimeout(None) # Reset timeout
            
            self.connected = True
            self.username = user
            self.lbl_my_name.config(text=f"👤 {user}")
            
            # Login Request
            req = {"cmd": "LOGIN", "username": user}
            self.send_json(req)
            
            # Switch GUI
            self.show_game()
            
            # Start Listening Thread
            t = threading.Thread(target=self.listen_to_server, daemon=True)
            t.start()
            
        except Exception as e:
            messagebox.showerror("Error Koneksi", f"Gagal terhubung: {e}")

    def send_json(self, data):
        if self.sock and self.connected:
            try:
                self.sock.sendall((json.dumps(data) + "\n").encode())
            except:
                self.handle_disconnect_event("Error sending data")

    def send_answer(self):
        ans = self.entry_answer.get().strip()
        if not ans: return
        
        self.send_json({"cmd": "ANSWER", "answer": ans})
        self.entry_answer.delete(0, tk.END)
        self.lbl_feedback.config(text="Mengirim...", fg="grey")

    def listen_to_server(self):
        buffer = ""
        while self.connected:
            try:
                data = self.sock.recv(4096).decode()
                if not data:
                    break
                
                buffer += data
                while "\n" in buffer:
                    msg_str, buffer = buffer.split("\n", 1)
                    if msg_str.strip():
                        try:
                            msg = json.loads(msg_str)
                            self.root.after(0, lambda m=msg: self.process_message(m))
                        except json.JSONDecodeError:
                            pass
            except Exception as e:
                break
        
        # Jika loop berhenti, berarti putus
        self.root.after(0, lambda: self.handle_disconnect_event("Koneksi terputus dari Server."))

    def handle_disconnect_event(self, reason):
        """Menangani putus koneksi: Reset UI, Tampilkan Pesan, Balik ke Login"""
        if not self.connected: return # Cegah double trigger
        
        self.connected = False
        if self.sock:
            try: self.sock.close()
            except: pass
            
        # Stop timer jika ada
        if self.timer_job:
            self.root.after_cancel(self.timer_job)
            self.timer_job = None

        messagebox.showinfo("Disconnected", f"{reason}\nSilakan login kembali.")
        self.show_login()

    # --- MESSAGE PROCESSING & UI UPDATE ---

    def process_message(self, msg):
        cmd = msg.get("cmd")
        
        if cmd == "INFO":
            pass 
            
        elif cmd == "QUESTION":
            q_text = msg.get("q")
            timer_secs = msg.get("timer", 0)
            
            self.lbl_question.config(text=q_text, fg="#2c3e50")
            self.lbl_feedback.config(text="", fg="black")
            self.frame_soal.config(bg="white")
            self.entry_answer.delete(0, tk.END)
            self.entry_answer.config(state="normal") # Pastikan aktif
            self.entry_answer.focus()
            
            if timer_secs > 0:
                self.start_timer(timer_secs)
            else:
                self.stop_local_timer() # Reset jika tidak ada timer

        elif cmd == "UPDATE_Q_LABEL":
            # REVISI: Update teks soal tanpa reset timer (untuk estafet)
            new_text = msg.get("text")
            self.lbl_question.config(text=new_text)

        elif cmd == "TIMER_STOP":
            # REVISI: Matikan hitung mundur segera
            self.stop_local_timer()
            self.lbl_timer.config(text="--")

        elif cmd == "FEEDBACK":
            # ... (kode feedback sama seperti sebelumnya) ...
            res = msg.get("result")
            txt = msg.get("msg")
            new_score = msg.get("new_score")
            
            self.lbl_my_score.config(text=f"Poin: {new_score}")
            
            if res == "correct":
                self.lbl_feedback.config(text=txt, fg="#27ae60")
                self.frame_soal.config(bg="#d5f5e3") 
            elif res == "wrong":
                self.lbl_feedback.config(text=txt, fg="#c0392b")
                self.frame_soal.config(bg="#fadbd8")
            else: 
                self.lbl_feedback.config(text=txt, fg="#e67e22")

            self.root.after(1000, lambda: self.frame_soal.config(bg="white"))

        elif cmd == "ANNOUNCEMENT":
            text = msg.get("msg")
            if "WAKTU HABIS" in text:
                self.stop_local_timer() # Pastikan timer stop
                self.lbl_timer.config(text="0")
                self.lbl_question.config(fg="#c0392b")
            elif "dikeluarkan" in text:
                self.handle_disconnect_event(text)

        elif cmd == "LEADERBOARD":
            data = msg.get("data")
            self.update_leaderboard(data)

        # --- TAMBAHAN BARU DI SINI ---
        elif cmd == "RESET_UI":
            # Bersihkan tampilan soal
            self.lbl_question.config(text="Menunggu Host memulai game...", fg="#7f8c8d")
            self.lbl_feedback.config(text="")
            self.frame_soal.config(bg="white")
            
            # Reset Timer & Input
            self.stop_local_timer()
            self.lbl_timer.config(text="--")
            self.entry_answer.delete(0, tk.END)
            
            # Reset Skor Saya (Visual saja, data asli nunggu update leaderboard)
            self.lbl_my_score.config(text="Poin: 0")
        # -----------------------------
        
        elif cmd == "GAME_OVER":
            final_data = msg.get("data")
            self.show_podium(final_data) # Panggil fungsi tampilan podium

    def start_timer(self, seconds):
        """Memulai hitung mundur lokal"""
        if self.timer_job:
            self.root.after_cancel(self.timer_job) # Reset timer sebelumnya
            
        self.lbl_timer.config(text=str(seconds))
        
        def _countdown(count):
            self.lbl_timer.config(text=str(count))
            if count > 0:
                self.timer_job = self.root.after(1000, _countdown, count-1)
            else:
                self.lbl_timer.config(text="0")
                
        self.timer_job = self.root.after(1000, _countdown, seconds-1)

    def update_leaderboard(self, data):
        """Menggambar ulang sidebar leaderboard dengan tampilan 'Card'"""
        # Bersihkan widget lama
        for widget in self.frame_lb_content.winfo_children():
            widget.destroy()
            
        for idx, p in enumerate(data):
            # Tentukan warna rank
            bg_col = "#34495e" # Default
            border_col = "#7f8c8d"
            
            if idx == 0: border_col = "#f1c40f" # Gold
            elif idx == 1: border_col = "#bdc3c7" # Silver
            elif idx == 2: border_col = "#d35400" # Bronze
            
            # Frame Kartu
            card = tk.Frame(self.frame_lb_content, bg=bg_col, highlightbackground=border_col, highlightthickness=1, padx=5, pady=5)
            card.pack(fill="x", padx=5, pady=2)
            
            # Layout Grid di dalam kartu
            # Rank
            tk.Label(card, text=f"#{idx+1}", font=("Arial", 10, "bold"), fg=border_col, bg=bg_col, width=3).pack(side=tk.LEFT)
            
            # Nama (Potong jika terlalu panjang)
            nm = p['name']
            if len(nm) > 10: nm = nm[:10] + ".."
            tk.Label(card, text=nm, font=("Arial", 10), fg="white", bg=bg_col).pack(side=tk.LEFT, padx=5)
            
            # Score
            tk.Label(card, text=str(p['score']), font=("Arial", 11, "bold"), fg="white", bg=bg_col).pack(side=tk.RIGHT)

    def stop_local_timer(self):
        """Menghentikan timer lokal client"""
        if self.timer_job:
            self.root.after_cancel(self.timer_job)
            self.timer_job = None

    def setup_podium_screen(self):
        self.frame_podium = tk.Frame(self.container, bg="#2c3e50")
        
        # 1. TOMBOL KEMBALI (Dipack duluan ke BAWAH agar selalu terlihat)
        tk.Button(self.frame_podium, text="KEMBALI KE LOGIN (DISCONNECT)", bg="#e74c3c", fg="white", font=("Arial", 12, "bold"), 
                  command=self.back_to_login_from_podium).pack(side=tk.BOTTOM, pady=20)
        
        # 2. HEADER (Dipack ke ATAS)
        tk.Label(self.frame_podium, text="🏆 HASIL AKHIR 🏆", font=("Segoe UI", 24, "bold"), bg="#2c3e50", fg="#f1c40f").pack(side=tk.TOP, pady=(20, 10))
        
        # 3. AREA PODIUM JUARA 1-3 (Dipack ke ATAS)
        self.frame_top3 = tk.Frame(self.frame_podium, bg="#2c3e50")
        self.frame_top3.pack(side=tk.TOP, fill="x", pady=10)
        
        # 4. AREA LIST SISANYA (Dipack memenuhi sisa ruang di TENGAH)
        f_list = tk.Frame(self.frame_podium, bg="white", padx=20, pady=20)
        f_list.pack(side=tk.TOP, fill="both", expand=True, padx=50, pady=(0, 20))
        
        tk.Label(f_list, text="Papan Skor Lengkap", font=("Arial", 12, "bold"), bg="white").pack(anchor="w")
        
        self.canvas_final = tk.Canvas(f_list, bg="white", highlightthickness=0)
        scroll = ttk.Scrollbar(f_list, orient="vertical", command=self.canvas_final.yview)
        self.frame_final_list = tk.Frame(self.canvas_final, bg="white")
        
        self.frame_final_list.bind("<Configure>", lambda e: self.canvas_final.configure(scrollregion=self.canvas_final.bbox("all")))
        self.canvas_final.create_window((0, 0), window=self.frame_final_list, anchor="nw", width=800) # Lebar disesuaikan window
        self.canvas_final.configure(yscrollcommand=scroll.set)
        
        self.canvas_final.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def back_to_login_from_podium(self):
        # Reset koneksi dan UI
        self.handle_disconnect_event("Logout dari Podium.")

    def show_podium(self, data):
        # Sembunyikan game, tampilkan podium
        self.frame_game.pack_forget()
        self.frame_podium.pack(fill="both", expand=True)
        
        # Bersihkan widget lama
        for w in self.frame_top3.winfo_children(): w.destroy()
        for w in self.frame_final_list.winfo_children(): w.destroy()
        
        if not data: return

        # --- LOGIKA PODIUM (JUARA 1, 2, 3) ---
        # Kita pakai Grid: 
        # Kolom 0: Juara 2 (Silver)
        # Kolom 1: Juara 1 (Gold) - Lebih Besar
        # Kolom 2: Juara 3 (Bronze)
        
        # Helper untuk buat kotak podium
        def create_pedestal(parent, player, color, height, order_text, col):
            f = tk.Frame(parent, bg=color, width=150, height=height)
            f.grid(row=1, column=col, padx=10, sticky="s") # Sticky S agar rata bawah
            f.pack_propagate(False) # Agar size tidak menciut
            
            # Isi teks
            tk.Label(f, text=order_text, font=("Arial", 30, "bold"), fg="white", bg=color).pack(pady=(10,0))
            if player:
                tk.Label(f, text=player['name'], font=("Arial", 14, "bold"), fg="white", bg=color).pack()
                tk.Label(f, text=f"{player['score']} pts", font=("Arial", 12), fg="white", bg=color).pack()
            else:
                tk.Label(f, text="-", bg=color).pack()

        # Frame Wrapper agar podium rata tengah
        f_center = tk.Frame(self.frame_top3, bg="#2c3e50")
        f_center.pack()

        # Data Juara (Ambil aman jika player < 3)
        p1 = data[0] if len(data) > 0 else None
        p2 = data[1] if len(data) > 1 else None
        p3 = data[2] if len(data) > 2 else None
        
        # Render Podium (Urutan Grid: 2 - 1 - 3)
        create_pedestal(f_center, p2, "#95a5a6", 160, "2", 0) # Silver
        create_pedestal(f_center, p1, "#f1c40f", 220, "1", 1) # Gold (Lebih Tinggi)
        create_pedestal(f_center, p3, "#d35400", 130, "3", 2) # Bronze

        # --- LOGIKA LIST BAWAH (RANK 4 KE BAWAH / SEMUA) ---
        # Tampilkan semua user di list bawah juga agar detail
        for idx, p in enumerate(data):
            bg = "#f0f0f0" if idx % 2 == 0 else "white"
            row = tk.Frame(self.frame_final_list, bg=bg, pady=5, padx=10)
            row.pack(fill="x")
            
            tk.Label(row, text=f"{idx+1}.", width=4, anchor="w", bg=bg, font=("Arial", 10, "bold")).pack(side=tk.LEFT)
            tk.Label(row, text=p['name'], width=20, anchor="w", bg=bg, font=("Arial", 10)).pack(side=tk.LEFT)
            tk.Label(row, text=str(p['score']), font=("Arial", 10, "bold"), bg=bg).pack(side=tk.RIGHT)


if __name__ == "__main__":
    root = tk.Tk()
    app = GameClient(root)
    root.mainloop()