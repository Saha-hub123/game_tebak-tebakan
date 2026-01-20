import asyncio
import json
import random
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from game_data import DEFAULT_SOAL, HOST, PORT

# --- 1. HELPER FUNCTIONS (Didefinisikan di awal agar tidak error) ---

clients = {}  # {writer: {"addr": addr, "username": "", "score": 0, "status": "Online", "last_ans": "-", "last_res": ""}}
questions = list(DEFAULT_SOAL)
current_question = None
server_loop = None
server_obj = None 
timer_task = None # Task untuk menghitung mundur

# State Game Global
game_state = {
    "round_active": False,
    "winner_found": False,
    "mode": "Normal",       # Normal, Rebutan, Estafet
    "order": "Random",      # Random, Sequential
    "seq_index": 0,         # Index untuk soal berurutan
    "current_turn": None,   # Username yg sedang giliran (Mode Estafet)
    "turn_list": [],        # List urutan giliran
    "answered_writers": set(), # <--- TAMBAHAN: Set untuk menyimpan siapa yang sudah jawab
    "used_question_indices": set(), # <--- TAMBAHAN: Untuk melacak soal yang sudah keluar
    # TAMBAHAN BARU UNTUK NAVIGASI:
    "history": [],        # Menyimpan index soal yang sudah keluar: [0, 5, 2, ...]
    "history_pointer": -1 # Menunjuk posisi soal saat ini di dalam history
}

async def send_json(writer, data):
    """Mengirim pesan JSON ke client tertentu"""
    try:
        if not writer.is_closing():
            writer.write((json.dumps(data) + "\n").encode())
            await writer.drain()
    except Exception as e:
        print(f"Error send_json: {e}")

async def broadcast(message_dict, exclude_writer=None):
    """Mengirim pesan ke semua client"""
    data = json.dumps(message_dict) + "\n"
    encoded = data.encode()
    for writer in list(clients.keys()):
        if writer != exclude_writer:
            try:
                if not writer.is_closing():
                    writer.write(encoded)
                    await writer.drain()
            except:
                pass

def get_leaderboard_data():
    lb = [{"name": d["username"], "score": d["score"]} for d in clients.values()]
    lb.sort(key=lambda x: x["score"], reverse=True)
    return lb

async def stop_timer():
    """Menghentikan timer jika ada"""
    global timer_task
    if timer_task:
        timer_task.cancel()
        try:
            await timer_task
        except asyncio.CancelledError:
            pass
        timer_task = None

# --- 2. GUI SERVER ---

class ServerGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Server Game Master - Tebak-Tebakan V3.5")
        self.root.geometry("1150x700")
        
        self.style = ttk.Style()
        self.style.theme_use('clam')
        
        self.is_running = False
        
        # --- Variables GUI ---
        self.var_timer_active = tk.BooleanVar(value=False)
        self.var_timer_seconds = tk.IntVar(value=10)
        self.var_soal_order = tk.StringVar(value="Random")
        
        # --- LAYOUT ---
        self.paned = tk.PanedWindow(root, orient=tk.HORIZONTAL)
        self.paned.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        self.frame_left = ttk.Frame(self.paned)
        self.frame_right = ttk.Frame(self.paned)
        
        self.paned.add(self.frame_left, minsize=450)
        self.paned.add(self.frame_right, minsize=500)

        self.setup_left_panel()
        self.setup_right_panel()

    def setup_left_panel(self):
        # 1. SERVER CONTROL
        lf_srv = ttk.LabelFrame(self.frame_left, text="Kontrol Server", padding=10)
        lf_srv.pack(fill="x", padx=5, pady=5)
        
        self.btn_start = tk.Button(lf_srv, text="▶ START SERVER", bg="#4CAF50", fg="white", font=("Arial", 10, "bold"), command=self.start_server)
        self.btn_start.pack(side=tk.LEFT, fill="x", expand=True, padx=2)
        
        self.btn_stop = tk.Button(lf_srv, text="⏹ STOP", bg="#F44336", fg="white", font=("Arial", 10, "bold"), state=tk.DISABLED, command=self.stop_server)
        self.btn_stop.pack(side=tk.LEFT, fill="x", expand=True, padx=2)
        
        self.lbl_status = tk.Label(lf_srv, text="Status: OFFLINE", fg="red", font=("Arial", 9, "bold"))
        self.lbl_status.pack(side=tk.LEFT, padx=10)

        # 2. GAME SETTINGS (Timer & Mode)
        lf_set = ttk.LabelFrame(self.frame_left, text="Pengaturan Game", padding=10)
        lf_set.pack(fill="x", padx=5, pady=5)

        # Row 1: Mode & Order
        f_row1 = tk.Frame(lf_set)
        f_row1.pack(fill="x", pady=2)
        
        tk.Label(f_row1, text="Mode:").pack(side=tk.LEFT)
        self.cb_mode = ttk.Combobox(f_row1, values=["Normal", "Rebutan", "Estafet (Bergantian)"], state="readonly", width=18)
        self.cb_mode.current(0)
        self.cb_mode.pack(side=tk.LEFT, padx=5)
        self.cb_mode.bind("<<ComboboxSelected>>", self.change_config)

        tk.Label(f_row1, text="Urutan:").pack(side=tk.LEFT, padx=(10,0))
        ttk.OptionMenu(f_row1, self.var_soal_order, "Random", "Random", "Sequential", command=self.change_config).pack(side=tk.LEFT)

        # Row 2: Timer
        f_row2 = tk.Frame(lf_set)
        f_row2.pack(fill="x", pady=5)
        
        chk_timer = ttk.Checkbutton(f_row2, text="Batasi Waktu (Timer)", variable=self.var_timer_active, command=self.change_config)
        chk_timer.pack(side=tk.LEFT)
        
        tk.Label(f_row2, text="Detik:").pack(side=tk.LEFT, padx=(5,2))
        sp_timer = ttk.Spinbox(f_row2, from_=5, to=60, textvariable=self.var_timer_seconds, width=5)
        sp_timer.pack(side=tk.LEFT)

        # 3. GAME CONTROL
        lf_game = ttk.LabelFrame(self.frame_left, text="Kontrol Soal", padding=10)
        lf_game.pack(fill="x", padx=5, pady=5)
        
        # Container untuk tombol Navigasi (Mulai / Next / Prev)
        self.fr_nav_btns = tk.Frame(lf_game)
        self.fr_nav_btns.pack(fill="x", pady=2)

        # Tombol MULAI (Awalnya muncul)
        self.btn_start_game = tk.Button(self.fr_nav_btns, text="▶ MULAI PERMAINAN", bg="#4CAF50", fg="white", font=("Arial", 11, "bold"), command=self.action_start_game)
        self.btn_start_game.pack(fill="x")

        # Tombol NEXT & PREV (Awalnya disembunyikan)
        self.btn_prev = tk.Button(self.fr_nav_btns, text="<< Soal Sebelumnya", command=self.trigger_prev_question)
        self.btn_next = tk.Button(self.fr_nav_btns, text="Soal Selanjutnya >>", bg="#2196F3", fg="white", font=("Arial", 10, "bold"), command=self.trigger_next_question)
        
        # Tombol Reset & Akhiri (Tetap sama)
        tk.Button(lf_game, text="Reset Skor & Index", bg="orange", command=self.reset_scores).pack(fill="x", pady=2)
        tk.Button(lf_game, text="🏁 AKHIRI GAME (Tampil Podium)", bg="#9C27B0", fg="white", font=("Arial", 10, "bold"), command=self.finish_game).pack(fill="x", pady=(5, 2))
        tk.Button(lf_game, text="⚙ Atur / Import Soal", command=self.open_question_manager).pack(fill="x", pady=5)

        # 4. TABEL CLIENT
        lf_table = ttk.LabelFrame(self.frame_left, text="Manajemen Client", padding=10)
        lf_table.pack(fill="both", expand=True, padx=5, pady=5)
        
        # Update kolom: Tambahkan 'IP'
        columns = ("IP", "Username", "Score", "Status")
        self.tree = ttk.Treeview(lf_table, columns=columns, show='headings')
        
        self.tree.heading("IP", text="IP Address") # Header IP
        self.tree.heading("Username", text="Username")
        self.tree.heading("Score", text="Score")
        self.tree.heading("Status", text="Status")
        
        self.tree.column("IP", width=100) # Lebar kolom IP
        self.tree.column("Username", width=120)
        self.tree.column("Score", width=60, anchor="center")
        self.tree.column("Status", width=80, anchor="center")
        
        self.tree.pack(fill="both", expand=True)

        self.context_menu = tk.Menu(self.root, tearoff=0)
        self.context_menu.add_command(label="KICK Client", command=self.action_kick)
        self.context_menu.add_command(label="Kurangi Poin (-1)", command=self.action_deduct)
        self.tree.bind("<Button-3>", self.show_context_menu)

    def setup_right_panel(self):
        # Header Info
        top_frame = tk.Frame(self.frame_right, bg="#333", height=60)
        top_frame.pack(fill="x")
        
        self.lbl_info_game = tk.Label(top_frame, text="MODE: NORMAL | Timer: OFF", bg="#333", fg="#FFD700", font=("Arial", 10))
        self.lbl_info_game.pack(side=tk.BOTTOM, pady=5)
        
        tk.Label(top_frame, text="DASHBOARD", bg="#333", fg="white", font=("Arial", 16, "bold")).pack(side=tk.TOP, pady=5)
        
        # --- TAMBAHAN BARU: DISPLAY SOAL ---
        # Frame khusus untuk soal agar rapi
        self.frame_q_display = tk.Frame(self.frame_right, bg="#fff3cd", padx=10, pady=10, relief=tk.RIDGE, bd=2)
        self.frame_q_display.pack(fill="x", padx=10, pady=(10, 0))
        
        tk.Label(self.frame_q_display, text="SOAL AKTIF:", font=("Arial", 8, "bold"), bg="#fff3cd", fg="#856404").pack(anchor="w")
        
        # Label untuk teks soalnya
        self.lbl_current_soal = tk.Label(self.frame_q_display, text="[Belum ada soal]", font=("Arial", 14, "bold"), bg="#fff3cd", fg="#333", wraplength=480, justify="center")
        self.lbl_current_soal.pack(fill="x", pady=5)
        # -----------------------------------

        # Canvas Scrollable
        self.canvas = tk.Canvas(self.frame_right, bg="#e0e0e0")
        self.scrollbar = ttk.Scrollbar(self.frame_right, orient="vertical", command=self.canvas.yview)
        self.scrollable_frame = tk.Frame(self.canvas, bg="#e0e0e0")

        self.scrollable_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")

    # --- HANDLERS ---
    def change_config(self, event=None):
        mode = self.cb_mode.get()
        order = self.var_soal_order.get()
        timer_on = self.var_timer_active.get()
        timer_sec = self.var_timer_seconds.get()
        
        game_state["mode"] = mode
        game_state["order"] = order
        
        status_txt = f"MODE: {mode.upper()} | Urutan: {order}"
        if timer_on:
            status_txt += f" | Timer: {timer_sec}s"
        else:
            status_txt += " | Timer: OFF"
            
        self.lbl_info_game.config(text=status_txt)

    # def trigger_next_question(self):
    #     if server_loop and self.is_running:
    #         # Reset UI Cards
    #         for w in clients:
    #             clients[w]['last_res'] = ""
    #             clients[w]['last_ans'] = "-"
            
    #         # Logic Timer UI
    #         use_timer = self.var_timer_active.get()
    #         seconds = self.var_timer_seconds.get()

    #         self.update_all_displays()
    #         asyncio.run_coroutine_threadsafe(next_question(use_timer, seconds), server_loop)

    def reset_scores(self):
        # Reset variable state
        game_state["seq_index"] = 0 
        game_state["history"] = []
        game_state["history_pointer"] = -1
        game_state["used_question_indices"] = set()
        
        # Reset UI Tombol
        self.btn_prev.pack_forget()
        self.btn_next.pack_forget()
        self.btn_start_game.pack(fill="x")
        
        for w in clients:
            clients[w]['score'] = 0
            clients[w]['last_ans'] = "-"
            clients[w]['last_res'] = ""
            
        self.set_question_display("[Belum ada soal]")
        self.update_all_displays()
        
        if server_loop:
            # Kirim perintah RESET_UI ke client agar layar mereka bersih
            asyncio.run_coroutine_threadsafe(broadcast({"cmd": "RESET_UI"}), server_loop) # <--- BARU
            asyncio.run_coroutine_threadsafe(broadcast({"cmd": "LEADERBOARD", "data": get_leaderboard_data()}), server_loop)
            asyncio.run_coroutine_threadsafe(broadcast({"cmd": "ANNOUNCEMENT", "msg": "Game di-reset kembali ke awal."}), server_loop)

    def show_context_menu(self, event):
        item = self.tree.identify_row(event.y)
        if item:
            self.tree.selection_set(item)
            self.context_menu.post(event.x_root, event.y_root)

    def action_kick(self):
        sel = self.tree.selection()
        if not sel: return
        # REVISI: Username ada di index 1 (karena index 0 sekarang IP Address)
        uname = self.tree.item(sel)['values'][1] 
        
        for w, d in clients.items():
            if d['username'] == uname:
                if server_loop: asyncio.run_coroutine_threadsafe(disconnect_client(w, kick=True), server_loop)
                break

    def action_deduct(self):
        sel = self.tree.selection()
        if not sel: return
        # REVISI: Username ada di index 1
        uname = self.tree.item(sel)['values'][1]
        
        for w, d in clients.items():
            if d['username'] == uname:
                clients[w]['score'] = max(0, clients[w]['score'] - 1)
                self.update_all_displays()
                if server_loop:
                    asyncio.run_coroutine_threadsafe(broadcast({"cmd": "LEADERBOARD", "data": get_leaderboard_data()}), server_loop)
                    asyncio.run_coroutine_threadsafe(send_json(w, {"cmd": "FEEDBACK", "result": "wrong", "msg": "Admin mengurangi poin.", "new_score": clients[w]['score']}), server_loop)
                break

    def update_all_displays(self):
        self.root.after(0, self._refresh_table)
        self.root.after(0, self._refresh_dashboard)

    # --- Dalam class ServerGUI, method _refresh_table ---
    def _refresh_table(self):
        for item in self.tree.get_children(): self.tree.delete(item)
        for w, data in clients.items():
            # Masukkan IP (data['addr'][0]) ke urutan pertama values
            self.tree.insert('', tk.END, values=(data['addr'][0], data['username'], data['score'], data['status']))

    def _refresh_dashboard(self):
        for widget in self.scrollable_frame.winfo_children(): widget.destroy()
        
        sorted_clients = sorted(clients.values(), key=lambda x: x['score'], reverse=True)
        
        # Info Giliran (Mode Estafet)
        if game_state["mode"].startswith("Estafet") and game_state["round_active"]:
            turn_lbl = tk.Label(self.scrollable_frame, text=f"GILIRAN SAAT INI: {game_state['current_turn']}", bg="yellow", fg="black", font=("Arial", 12, "bold"))
            turn_lbl.pack(fill="x", pady=5)

        for idx, data in enumerate(sorted_clients):
            # Warna Border
            bc = "#ddd"
            if idx == 0: bc = "#FFD700"
            elif idx == 1: bc = "#C0C0C0"
            elif idx == 2: bc = "#CD7F32"
            
            # Highlight jika sedang giliran (Estafet)
            is_turn = False
            if game_state["mode"].startswith("Estafet") and data['username'] == game_state["current_turn"]:
                bc = "#007bff" # Biru untuk yang giliran
                is_turn = True

            bg_color = "white"
            status_text = ""
            if data.get('last_res') == 'correct':
                bg_color = "#d4edda"
                status_text = "✅ Benar"
            elif data.get('last_res') == 'wrong':
                bg_color = "#f8d7da"
                status_text = "❌ Salah"
            elif data.get('last_res') == 'late':
                bg_color = "#fff3cd"
                status_text = "⚠ Telat/Skip"

            card = tk.Frame(self.scrollable_frame, bg=bg_color, highlightbackground=bc, highlightthickness=3 if is_turn else 1, padx=10, pady=8)
            card.pack(fill="x", padx=10, pady=4)
            
            fr_info = tk.Frame(card, bg=bg_color)
            fr_info.pack(side=tk.LEFT, fill="both", expand=True)
            
            nm_font = ("Arial", 12, "bold") if not is_turn else ("Arial", 14, "bold")
            tk.Label(fr_info, text=f"#{idx+1} {data['username']}", font=nm_font, bg=bg_color).pack(anchor="w")
            
            last_ans = data.get('last_ans', '-')
            tk.Label(fr_info, text=f"Jawab: {last_ans} ({status_text})", font=("Arial", 10), fg="#555", bg=bg_color).pack(anchor="w")

            tk.Label(card, text=str(data['score']), font=("Impact", 20), fg="#333", bg=bg_color).pack(side=tk.RIGHT)

    def open_question_manager(self):
        win = tk.Toplevel(self.root)
        win.title("Manajer Soal")
        win.geometry("500x400")
        
        fr_tool = tk.Frame(win)
        fr_tool.pack(fill="x", padx=5, pady=5)
        tk.Button(fr_tool, text="Import dari .txt", command=lambda: self.import_txt(list_soal)).pack(side=tk.LEFT)
        tk.Button(fr_tool, text="Hapus Terpilih", command=lambda: self.delete_soal(list_soal)).pack(side=tk.LEFT, padx=5)
        
        list_soal = tk.Listbox(win, selectmode=tk.EXTENDED)
        list_soal.pack(fill="both", expand=True, padx=5, pady=5)
        
        def refresh_list():
            list_soal.delete(0, tk.END)
            for i, s in enumerate(questions):
                prefix = "[v] " if s['active'] else "[ ] "
                list_soal.insert(tk.END, f"{prefix} {s['q']} (Jwb: {s['a']})")
        
        refresh_list()
        
        def toggle_active(event):
            sel = list_soal.curselection()
            if sel:
                idx = sel[0]
                questions[idx]['active'] = not questions[idx]['active']
                refresh_list()
        
        list_soal.bind('<Double-Button-1>', toggle_active)

    def import_txt(self, listbox_widget):
        file_path = filedialog.askopenfilename(filetypes=[("Text Files", "*.txt")])
        if file_path:
            try:
                with open(file_path, 'r') as f:
                    count = 0
                    for line in f:
                        if "|" in line:
                            parts = line.strip().split('|')
                            if len(parts) >= 2:
                                q_txt = parts[0].strip()
                                a_txt = parts[1].strip()
                                questions.append({"q": q_txt, "a": a_txt, "active": True})
                                count += 1
                messagebox.showinfo("Sukses", f"Berhasil import {count} soal.")
                listbox_widget.delete(0, tk.END)
                for s in questions:
                    prefix = "[v] " if s['active'] else "[ ] "
                    listbox_widget.insert(tk.END, f"{prefix} {s['q']} (Jwb: {s['a']})")
            except Exception as e:
                messagebox.showerror("Error", str(e))

    def delete_soal(self, listbox):
        sel = listbox.curselection()
        if not sel: return
        for index in sorted(sel, reverse=True):
            del questions[index]
        listbox.delete(0, tk.END)
        for s in questions:
            prefix = "[v] " if s['active'] else "[ ] "
            listbox.insert(tk.END, f"{prefix} {s['q']} (Jwb: {s['a']})")

    # --- SERVER CORE ---
    def start_server(self):
        self.is_running = True
        self.btn_start.config(state=tk.DISABLED)
        self.btn_stop.config(state=tk.NORMAL)
        self.lbl_status.config(text="Status: ONLINE", fg="green")
        t = threading.Thread(target=self.run_async_server, daemon=True)
        t.start()

    def stop_server(self):
        self.is_running = False
        if server_obj: server_obj.close()
        self.btn_start.config(state=tk.NORMAL)
        self.btn_stop.config(state=tk.DISABLED)
        self.lbl_status.config(text="Status: STOPPED", fg="red")
        if server_loop: asyncio.run_coroutine_threadsafe(disconnect_all(), server_loop)

    def run_async_server(self):
        global server_loop, server_obj
        server_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(server_loop)
        
        server_coro = asyncio.start_server(handle_client, HOST, PORT)
        server_obj = server_loop.run_until_complete(server_coro)
        
        try: server_loop.run_forever()
        except: pass
        finally: server_loop.close()
    
    def finish_game(self):
        """Mengirim sinyal Game Over + Data Final ke semua client"""
        if not clients:
            messagebox.showwarning("Info", "Tidak ada client aktif.")
            return
            
        final_data = get_leaderboard_data() # Ambil data skor terakhir

        # Tambahkan ini:
        self.set_question_display("🏁 PERMAINAN SELESAI 🏁")
        
        # Broadcast command khusus 'GAME_OVER'
        if server_loop:
            asyncio.run_coroutine_threadsafe(broadcast({
                "cmd": "GAME_OVER", 
                "data": final_data
            }), server_loop)
            
        self.lbl_status.config(text="Status: GAME FINISHED")
        # Opsional: Matikan timer server
        if server_loop:
             asyncio.run_coroutine_threadsafe(stop_timer(), server_loop)

    def set_question_display(self, text):
        """Mengupdate tampilan soal di Dashboard Server"""
        self.lbl_current_soal.config(text=text)

    def action_start_game(self):
        """Mengubah tombol Mulai menjadi Next/Prev dan memicu soal pertama"""
        self.btn_start_game.pack_forget() # Sembunyikan tombol Mulai
        
        # Tampilkan tombol Prev & Next bersebelahan
        self.btn_prev.pack(side=tk.LEFT, fill="x", expand=True, padx=(0, 2))
        self.btn_next.pack(side=tk.LEFT, fill="x", expand=True, padx=(2, 0))
        
        # Jalankan soal pertama
        self.trigger_next_question()

    def trigger_prev_question(self):
        """Mundur ke soal sebelumnya dalam history"""
        if server_loop and self.is_running:
            self._reset_ui_state()
            use_timer = self.var_timer_active.get()
            seconds = self.var_timer_seconds.get()
            asyncio.run_coroutine_threadsafe(navigate_question("PREV", use_timer, seconds), server_loop)

    def trigger_next_question(self):
        """Maju ke soal berikutnya"""
        if server_loop and self.is_running:
            self._reset_ui_state()
            use_timer = self.var_timer_active.get()
            seconds = self.var_timer_seconds.get()
            asyncio.run_coroutine_threadsafe(navigate_question("NEXT", use_timer, seconds), server_loop)

    def _reset_ui_state(self):
        # Helper untuk reset status jawaban client di UI
        for w in clients:
            clients[w]['last_res'] = ""
            clients[w]['last_ans'] = "-"
        self.update_all_displays()

# --- 3. ASYNC LOGIC (GAMEPLAY) ---

async def handle_client(reader, writer):
    addr = writer.get_extra_info('peername')
    clients[writer] = {"addr": addr, "username": "...", "score": 0, "status": "Online", "last_ans": "-", "last_res": ""}
    gui.update_all_displays()

    try:
        while True:
            data = await reader.readline()
            if not data: break
            msg = json.loads(data.decode().strip())
            cmd = msg.get("cmd")

            if cmd == "LOGIN":
                user = msg.get("username")
                clients[writer]["username"] = user
                gui.update_all_displays()
                await send_json(writer, {"cmd": "INFO", "msg": "Menunggu Host...", "score": 0})
                await broadcast({"cmd": "LEADERBOARD", "data": get_leaderboard_data()})

            elif cmd == "ANSWER":
                ans = msg.get("answer", "").lower().strip()
                clients[writer]["last_ans"] = ans
                await process_answer(writer, ans)

    except: pass
    finally: await disconnect_client(writer)

async def process_answer(writer, answer):
    global current_question
    
    if not current_question or not game_state["round_active"]:
        await send_json(writer, {"cmd": "FEEDBACK", "result": "wrong", "msg": "Soal ditutup!", "new_score": clients[writer]["score"]})
        return

    c_data = clients[writer]
    kunci = current_question["a"].lower()
    mode = game_state["mode"]

    # --- LOGIKA BARU: NORMAL MODE (1x Jawab) ---
    if mode == "Normal":
        if writer in game_state["answered_writers"]:
            # Jika user sudah ada di set, tolak jawaban
            await send_json(writer, {"cmd": "FEEDBACK", "result": "wrong", "msg": "Kesempatan habis (1x jawab)!", "new_score": c_data["score"]})
            return
        else:
            # Masukkan ke set agar tidak bisa jawab lagi
            game_state["answered_writers"].add(writer)

    # ... (Logika Estafet & Rebutan tetap sama) ...
    # LOGIKA ESTAFET (GILIRAN)
    if mode.startswith("Estafet"):
        if c_data["username"] != game_state["current_turn"]:
            await send_json(writer, {"cmd": "FEEDBACK", "result": "wrong", "msg": "Bukan giliranmu!", "new_score": c_data["score"]})
            return

    # LOGIKA REBUTAN
    if mode == "Rebutan" and game_state["winner_found"]:
        c_data["last_res"] = "late"
        gui.update_all_displays()
        await send_json(writer, {"cmd": "FEEDBACK", "result": "wrong", "msg": "TELAT! Sudah ada yg benar.", "new_score": c_data["score"]})
        return

    # CEK JAWABAN (Logic Penilaian)
    if answer == kunci:
        # BENAR
        bonus = 1
        if mode == "Rebutan": 
            bonus = 2
            game_state["winner_found"] = True

        c_data["score"] += bonus
        c_data["last_res"] = "correct"
        gui.update_all_displays()
        
        await send_json(writer, {"cmd": "FEEDBACK", "result": "correct", "msg": f"BENAR! +{bonus}", "new_score": c_data["score"]})
        await broadcast({"cmd": "ANNOUNCEMENT", "msg": f"{c_data['username']} menjawab BENAR!"})
        
        # Jika Mode Normal pun user Benar, ronde tidak stop (user lain masih boleh jawab 1x)
        # Kecuali estafet/rebutan
        if mode.startswith("Estafet") or mode == "Rebutan":
            await stop_timer()
            game_state["round_active"] = False
            
            # Kirim sinyal STOP TIMER ke client
            await broadcast({"cmd": "TIMER_STOP"}) 
            await broadcast({"cmd": "ANNOUNCEMENT", "msg": "Soal Selesai (Terjawab). Tunggu Host."})

    else:
        # SALAH
        penalty = 1
        c_data["score"] = max(0, c_data["score"] - penalty)
        c_data["last_res"] = "wrong"
        gui.update_all_displays()
        
        # Kirim feedback salah
        msg_salah = f"SALAH! -{penalty}"
        if mode == "Normal":
            msg_salah += " (Kesempatan habis)"
            
        await send_json(writer, {"cmd": "FEEDBACK", "result": "wrong", "msg": msg_salah, "new_score": c_data["score"]})
        
        if mode.startswith("Estafet"):
            await pass_estafet_turn()

    await broadcast({"cmd": "LEADERBOARD", "data": get_leaderboard_data()})

async def pass_estafet_turn():
    """Melempar giliran ke user berikutnya di Leaderboard"""
    lb = get_leaderboard_data()
    if not lb: return

    current = game_state["current_turn"]
    next_user = None
    
    # Cari index user saat ini
    curr_idx = -1
    for i, u in enumerate(lb):
        if u['name'] == current:
            curr_idx = i
            break
    
    if curr_idx != -1 and curr_idx + 1 < len(lb):
        next_user = lb[curr_idx + 1]['name']
    else:
        next_user = lb[0]['name']

    game_state["current_turn"] = next_user
    gui.update_all_displays()
    
    # --- LOGIKA BARU: Update tampilan soal di client ---
    # Kita kirim ulang teks soal dengan nama baru, tapi TANPA me-reset timer client
    if current_question:
        new_text = f"[Estafet: {next_user}] {current_question['q']}"
        await broadcast({"cmd": "UPDATE_Q_LABEL", "text": new_text}) # Command baru
        
    await broadcast({"cmd": "ANNOUNCEMENT", "msg": f"Salah! Giliran dilempar ke: {next_user}"})

# --- GANTI fungsi async next_question yang lama dengan yang ini ---

async def navigate_question(direction, use_timer, seconds):
    global current_question, timer_task

    # 1. Ambil soal yang aktif saja
    active_indices = [i for i, q in enumerate(questions) if q.get('active', True)]
    total_soal = len(active_indices)
    
    if not active_indices:
        gui.log("[WARNING] Tidak ada soal aktif.")
        return

    # 2. Logika Pointer History
    ptr = game_state["history_pointer"]
    hist = game_state["history"]
    selected_real_index = -1

    if direction == "PREV":
        if ptr > 0:
            ptr -= 1
            game_state["history_pointer"] = ptr
            selected_real_index = hist[ptr]
        else:
            return # Mentok di awal
            
    elif direction == "NEXT":
        # Cek apakah kita hanya maju di dalam history (Redo)
        if ptr < len(hist) - 1:
            ptr += 1
            game_state["history_pointer"] = ptr
            selected_real_index = hist[ptr]
        else:
            # --- LOGIKA BARU: Generate Soal BARU & Cek Stok Soal ---
            
            # Cek apakah soal sudah habis SEBELUM memilih
            if game_state["order"] == "Random":
                if len(game_state["used_question_indices"]) >= total_soal:
                    messagebox.showinfo("Info", "Semua soal sudah ditampilkan!\nSilakan Reset Game untuk mengulang.")
                    return # STOP DI SINI
                
                # Pilih soal yang belum keluar
                available = [i for i in active_indices if i not in game_state["used_question_indices"]]
                selected_real_index = random.choice(available)
                game_state["used_question_indices"].add(selected_real_index)
                
            else:
                # Sequential
                if game_state["seq_index"] >= total_soal:
                    messagebox.showinfo("Info", "Semua soal sudah ditampilkan (Urutan Selesai)!\nSilakan Reset Game.")
                    return # STOP DI SINI
                
                selected_real_index = active_indices[game_state["seq_index"]]
                game_state["seq_index"] += 1
            
            # Simpan ke history
            game_state["history"].append(selected_real_index)
            game_state["history_pointer"] += 1
            ptr = game_state["history_pointer"]

    # 3. Setup Soal
    soal = questions[selected_real_index]
    current_question = soal
    
    # Format Teks Soal (Soal Ke X dari Y)
    nomor_soal = ptr + 1
    info_prefix = f"[Soal {nomor_soal}/{total_soal}]"
    
    # Reset State Round
    game_state["round_active"] = True
    game_state["winner_found"] = False
    game_state["answered_writers"] = set()

    # Estafet Setup
    if game_state["mode"].startswith("Estafet"):
        lb = get_leaderboard_data()
        turn = lb[0]['name'] if lb else "..."
        game_state["current_turn"] = turn
        msg_q = f"{info_prefix} [Giliran: {turn}] {soal['q']}"
    else:
        msg_q = f"{info_prefix} {soal['q']}"

    # 4. Update GUI & Broadcast
    gui.root.after(0, lambda: gui.set_question_display(msg_q))
    
    timer_val = seconds if use_timer else 0
    await broadcast({
        "cmd": "QUESTION", 
        "q": msg_q, 
        "timer": timer_val
    })
    
    gui.update_all_displays()

    # 5. Timer
    await stop_timer()
    if use_timer:
        timer_task = asyncio.create_task(run_timer(seconds))

async def run_timer(seconds):
    """Menghitung mundur waktu"""
    try:
        # Kirim info waktu ke client (Optional: jika client punya fitur timer)
        for i in range(seconds, 0, -1):
            if not game_state["round_active"]: break
            await asyncio.sleep(1)
            # Bisa broadcast sisa waktu jika mau (tapi spammy), cukup internal server memutus
        
        if game_state["round_active"]:
            game_state["round_active"] = False
            
            # Jika Estafet dan waktu habis -> Lempar giliran atau tutup soal?
            # Sederhananya: Tutup soal saja agar game tidak menggantung selamanya
            await broadcast({"cmd": "ANNOUNCEMENT", "msg": "WAKTU HABIS! Soal ditutup."})
            gui.update_all_displays()
            
    except asyncio.CancelledError:
        pass

async def disconnect_all():
    for writer in list(clients.keys()):
        await disconnect_client(writer)

async def disconnect_client(writer, kick=False):
    if writer in clients:
        try:
            if kick:
                msg = {"cmd": "ANNOUNCEMENT", "msg": "Kicked by Admin."}
                writer.write((json.dumps(msg) + "\n").encode())
                await writer.drain()
            del clients[writer]
            writer.close()
            await writer.wait_closed()
        except: pass
        gui.update_all_displays()
        await broadcast({"cmd": "LEADERBOARD", "data": get_leaderboard_data()})

if __name__ == "__main__":
    root = tk.Tk()
    gui = ServerGUI(root)
    root.mainloop()