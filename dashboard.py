import re
import sys
import time
import math
import queue
import struct
import threading
import tkinter as tk
import customtkinter as ctk
import serial
import serial.tools.list_ports
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

X_NAMES = "zero ra sp gp tp t0 t1 t2 s0 s1 a0 a1 a2 a3 a4 a5 a6 a7 s2 s3 s4 s5 s6 s7 s8 s9 s10 s11 t3 t4 t5 t6".split()
F_NAMES = "ft0 ft1 ft2 ft3 ft4 ft5 ft6 ft7 fs0 fs1 fa0 fa1 fa2 fa3 fa4 fa5 fa6 fa7 fs2 fs3 fs4 fs5 fs6 fs7 fs8 fs9 fs10 fs11 ft8 ft9 ft10 ft11".split()
def disassemble(word):
    op=word&127; rd=(word>>7)&31; f3=(word>>12)&7; r1=(word>>15)&31; r2=(word>>20)&31; f7=word>>25
    def signed(n,b): return n-(1<<b) if n&(1<<(b-1)) else n
    x,y,z=X_NAMES[rd],X_NAMES[r1],X_NAMES[r2]
    immediate=signed(word>>20,12)
    if op==0x33:
        if f7==1: name=["mul","mulh","mulhsu","mulhu","div","divu","rem","remu"][f3]
        elif f7==5: name={4:"min",5:"minu",6:"max",7:"maxu"}.get(f3,"unknown")
        elif f7==0x30: name={1:"rol",5:"ror"}.get(f3,"unknown")
        elif f7==0x20: name={0:"sub",4:"xnor",5:"sra",6:"orn",7:"andn"}.get(f3,"unknown")
        elif f7==4 and f3==4: return f"zext.h {x}, {y}"
        else: name=["add","sll","slt","sltu","xor","srl","or","and"][f3]
        return f"{name} {x}, {y}, {z}"
    if op==0x13:
        special={0x600:"clz",0x601:"ctz",0x602:"cpop",0x604:"sext.b",0x605:"sext.h",0x698:"rev8",0x287:"orc.b"}
        if f3 in (1,5) and word>>20 in special:return f"{special[word>>20]} {x}, {y}"
        name=["addi","slli","slti","sltiu","xori","srli","ori","andi"][f3]
        if f3==5 and f7==0x20:name="srai"
        if f3==5 and f7==0x30:name="rori"
        return f"{name} {x}, {y}, {r2 if f3 in (1,5) else immediate}"
    if op in (3,7):
        name="flw" if op==7 else {0:"lb",1:"lh",2:"lw",4:"lbu",5:"lhu"}.get(f3,"load?")
        return f"{name} {F_NAMES[rd] if op==7 else x}, {immediate}({y})"
    if op in (0x23,0x27):
        offset=signed((word>>25<<5)|((word>>7)&31),12)
        name="fsw" if op==0x27 else {0:"sb",1:"sh",2:"sw"}.get(f3,"store?")
        return f"{name} {F_NAMES[r2] if op==0x27 else z}, {offset}({y})"
    if op==0x53:
        if f7 in (0,4,8,12):return f"{dict(zip((0,4,8,12),('fadd.s','fsub.s','fmul.s','fdiv.s')))[f7]} {F_NAMES[rd]}, {F_NAMES[r1]}, {F_NAMES[r2]}"
        if f7==0x68:return f"fcvt.s.{'wu' if r2 else 'w'} {F_NAMES[rd]}, {y}"
        if f7==0x78:return f"fmv.w.x {F_NAMES[rd]}, {y}"
        if f7==0x70:return f"fmv.x.w {x}, {F_NAMES[r1]}"
        if f7==0x10:return f"{['fsgnj.s','fsgnjn.s','fsgnjx.s'][min(f3,2)]} {F_NAMES[rd]}, {F_NAMES[r1]}, {F_NAMES[r2]}"
    if op in (0x37,0x17):return f"{'lui' if op==0x37 else 'auipc'} {x}, 0x{word>>12:X}"
    if op==0x67:return f"jalr {x}, {immediate}({y})"
    if op==0x6f:
        offset=signed(((word>>31)<<20)|(((word>>12)&255)<<12)|(((word>>20)&1)<<11)|(((word>>21)&1023)<<1),21)
        return f"jal {x}, {offset:+d}"
    if op==0x63:
        offset=signed(((word>>31)<<12)|(((word>>7)&1)<<11)|(((word>>25)&63)<<5)|(((word>>8)&15)<<1),13)
        return f"{dict(zip((0,1,4,5,6,7),('beq','bne','blt','bge','bltu','bgeu'))).get(f3,'branch?')} {y}, {z}, {offset:+d}"
    if op==0x73:return f"{dict(zip((1,2,3,5,6,7),('csrrw','csrrs','csrrc','csrrwi','csrrsi','csrrci'))).get(f3,'system')} {x}, 0x{word>>20:03X}, {y if f3<5 else r1}"
    return f".word 0x{word:08X}"

# =============================================================================
# GLOBAL CONFIGURATION
# =============================================================================
DEFAULT_PORT = "COM3"
BAUD_RATE    = 115200
MAX_LOG_LINES = 10000

# Host-owned architectural test oracle. Never accept the sender's expected word
# as proof. Cache-dependent expectations are resolved from packet-zero switches.
SELFTEST_EXPECTED = {
    "FCSR_RESET":0, "LW_ADD_INTERLOCK":14, "LW_SW_INTERLOCK":7,
    "FLW_FMUL_F0":0x3F800000, "MUL":200, "MULH":0, "MULHSU":0xFFFFFFFF,
    "MULHU":0xFFFFFFFE, "DIV_ZERO":0xFFFFFFFF, "DIVU_ZERO":0xFFFFFFFF,
    "REM_ZERO":0x12345678, "REMU_ZERO":0x12345678, "DIV_OVERFLOW":0x80000000,
    "REM_OVERFLOW":0, "REV8":0x3F800000, "CPOP_ZERO":0, "CPOP_ONES":32,
    "CLZ_ZERO":32, "CTZ_ZERO":32, "MAX_SIGNED":5, "MAX_UNSIGNED":0xFFFFFFFF,
    "POS_INF":0x7F800000, "POS_INF_FLAGS":8, "NEG_INF":0xFF800000,
    "NEG_INF_FLAGS":8, "NAN_DIV":0x7FC00000, "NAN_DIV_FLAGS":16,
    "NAN_SUB":0x7FC00000, "NAN_SUB_FLAGS":16, "NAN_MUL":0x7FC00000,
    "NAN_MUL_FLAGS":16, "NEG_ZERO":0x80000000, "NEG_ZERO_FLAGS":0,
    "TIE_EVEN":0x3F800000, "TIE_EVEN_FLAGS":1, "TIE_ODD":0x3F800002,
    "TIE_ODD_FLAGS":1, "SUBNORMAL_EXACT":0x00400000, "SUBNORMAL_EXACT_FLAGS":0,
    "SUBNORMAL_INEXACT":0, "SUBNORMAL_INEXACT_FLAGS":3,
    "SUBNORMAL_ADD":2, "SUBNORMAL_ADD_FLAGS":0, "OVERFLOW":0x7F800000,
    "OVERFLOW_FLAGS":5, "CACHE_SPATIAL_DATA":10, "CACHE_SPATIAL_MISSES":(1,4),
    "CACHE_CONFLICT_DATA":9, "LOOP_100_EXIT":0, "BTB_MISPREDICT_OBSERVED":1,
    "ICACHE_HIT_OBSERVED":(0,1), "DCACHE_HIT_OBSERVED":(0,1),
    "ICACHE_MISS_OBSERVED":1, "CSR_CYCLE_ACTIVE":1, "CSR_INSTRET_ACTIVE":1,
    "CSR_STALL_ACTIVE":1, "SELFTEST_FAILURES":0,
}

def expected_input_bits(iteration):
    return 0x3F800000 + (iteration % 16)*0x100000 + (0x600000 if iteration % 7 == 0 else 0)

def expected_integer_result(iteration, switches):
    mode = (switches >> 14) & 3
    if mode == 3:
        return {1:0xFFFFFFFF,2:0xFFFFFFFF,3:0xFFFFFFFF,4:0x80000000,
                5:0xFFFFFFFF,6:0,7:1,8:0xFFFFFFFF,9:0x80000000,
                10:0xFFFFFFFF,11:32}.get(switches & 255,0xFFFFFFFF)
    result = (iteration+100)//7
    if mode == 2:
        for j in range(16): result ^= iteration+j
    return result

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("dark-blue")


# =============================================================================
# HOST GOLDEN REFERENCE MATHEMATICAL MODEL (IEEE-754 + RV32M + ZBB)
# =============================================================================
class HostGoldenModel:
    def __init__(self):
        self.ema_state = 0.0

    def reset(self):
        self.ema_state = 0.0

    @staticmethod
    def f32(val: float) -> float:
        """Force Python 64-bit float to exact 32-bit IEEE-754 single precision."""
        try:
            return struct.unpack("!f", struct.pack("!f", float(val)))[0]
        except OverflowError:
            return math.copysign(float("inf"), val)

    @staticmethod
    def float_to_hex(val: float) -> str:
        if math.isnan(val):
            return "7FC00000"
        return f"{struct.unpack('!I', struct.pack('!f', val))[0]:08X}"

    @staticmethod
    def hex_to_float(hex_str: str) -> float:
        raw = int(hex_str, 16) & 0xFFFFFFFF
        return struct.unpack("!f", struct.pack("!I", raw))[0]

    @staticmethod
    def zbb_cpop(val: int) -> int:
        return bin(val & 0xFFFFFFFF).count("1")

    def step(self, iter_idx: int, sw_val: int, raw_hex: str) -> tuple[str, int, str]:
        """Returns (expected_fpu_hex, expected_cpop, fault_description)"""
        mode       = (sw_val >> 14) & 0x3
        input_seed = sw_val & 0xFF
        raw_int    = int(raw_hex, 16) & 0xFFFFFFFF
        expected_cpop = self.zbb_cpop(raw_int)

        if mode == 0x3:
            # Diagnostic Fault Injection Mode
            desc_map = {
                0x01: "+Infinity (1.0f / 0.0f) [DZ=1]",
                0x02: "-Infinity (-1.0f / 0.0f) [DZ=1]",
                0x03: "Quiet NaN (0.0f / 0.0f) [NV=1]",
                0x04: "Quiet NaN (Inf - Inf) [NV=1]",
                0x05: "Quiet NaN (0.0f * Inf) [NV=1]",
                0x06: "Signed Negative Zero (-0.0f)",
                0x07: "IEEE-754 RNE Tie-to-Even (GRS)",
                0x08: "RV32M Int Div/0 -> 0xFFFFFFFF (-1)",
                0x09: "RV32M Signed Overflow (INT_MIN/-1)",
                0x0A: "Zbb Signed MAX vs Unsigned MAXU",
                0x0B: "Zbb Boundary CLZ(0)=32, CTZ(0)=32",
            }
            desc = desc_map.get(input_seed, f"Raw Seed Fault (0x{input_seed:02X})")
            expected = {1:0x7F800000,2:0xFF800000,3:0x7FC00000,4:0x7FC00000,5:0x7FC00000,
                        6:0x80000000,7:0x3F000002,8:0xFFFFFFFF,9:0x80000000,10:5,11:0x00200020}.get(input_seed,sw_val)
            self.ema_state = self.hex_to_float(f"{expected:08X}")
            return f"{expected:08X}", self.zbb_cpop(expected), desc

        # Normal Flight Mode EMA Filter
        alpha = self.f32(float(input_seed) / 255.0)
        one_minus_alpha = self.f32(1.0 - alpha)
        x_val = self.hex_to_float(raw_hex)

        if iter_idx == 0:
            self.ema_state = x_val
        else:
            term1 = self.f32(alpha * x_val)
            term2 = self.f32(one_minus_alpha * self.ema_state)
            self.ema_state = self.f32(term1 + term2)

        exp_hex = self.float_to_hex(self.ema_state)
        return exp_hex, expected_cpop, f"Flight EMA (alpha={alpha:.3f})"


# =============================================================================
# CUSTOM CIRCULAR ARC GAUGE WIDGET
# =============================================================================
class CircularGauge(tk.Canvas):
    def __init__(self, parent, title: str, max_val: float, unit: str, color: str):
        super().__init__(parent, width=175, height=155, bg="#252526", highlightthickness=0)
        self.title   = title
        self.max_val = max_val
        self.unit    = unit
        self.color   = color

        # Background Arc
        self.create_arc(20, 15, 155, 150, start=210, extent=-240,
                        style=tk.ARC, outline="#3A3D41", width=12)
        # Foreground Value Arc
        self.fg_arc = self.create_arc(20, 15, 155, 150, start=210, extent=0,
                                      style=tk.ARC, outline=self.color, width=12)
        # Numeric Readout
        self.val_text = self.create_text(87, 80, text=f"0{self.unit}",
                                         fill="#FFFFFF", font=("Consolas", 16, "bold"))
        # Title Label
        self.create_text(87, 135, text=self.title,
                         fill="#CCCCCC", font=("Consolas", 10, "bold"))

    def set_value(self, val: float):
        if val is None:
            self.itemconfig(self.fg_arc,extent=0)
            self.itemconfig(self.val_text,text="N/A")
            return
        clamped = max(0.0, min(val, self.max_val))
        ratio   = clamped / self.max_val if self.max_val > 0 else 0.0
        extent  = -240.0 * ratio
        self.itemconfig(self.fg_arc, extent=extent)
        if self.unit == "%":
            self.itemconfig(self.val_text, text=f"{val:.1f}%")
        elif self.max_val <= 2.0:
            self.itemconfig(self.val_text, text=f"{val:.2f}")
        else:
            self.itemconfig(self.val_text, text=f"{int(val)}")


# =============================================================================
# MAIN HYBRID VERIFICATION DASHBOARD
# =============================================================================
class RISCVTelemetryDashboard(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("RV32IMF+Zbb Avionics Telemetry & Micro-Architectural Verification Dashboard")
        self.geometry("1680x960")
        self.configure(fg_color="#1E1E1E")

        self.data_queue      = queue.Queue(maxsize=20000)
        self.golden_model    = HostGoldenModel()
        self.pause_autoscroll = False
        self.log_line_count  = 0
        self.serial_conn     = None
        self.running         = True
        self.sim_running     = False

        # Telemetry History Arrays
        self.x_iters  = []
        self.y_raw    = []
        self.y_filt   = []

        self.prev_cycles  = 0
        self.prev_instret = 0
        self.prev_dmiss   = 0

        self.input_generation = 0
        self.port_name = DEFAULT_PORT
        self.source = "LIVE"
        self.received = set()
        self.failures = 0
        self.check_count = 0
        self.check_results = {}
        self.last_iter = -1
        self.last_cache_rates = (None,None)
        self.hardware_status = None
        self._build_ui()
        self._reset_readouts()
        self.protocol("WM_DELETE_WINDOW",self._close)
        self._start_serial_thread()
        self.after(30, self._process_queue)

    # -------------------------------------------------------------------------
    # UI CONSTRUCTION
    # -------------------------------------------------------------------------
    def _build_ui(self):
        self.grid_columnconfigure(0, weight=5)
        self.grid_columnconfigure(1, weight=5)
        self.grid_rowconfigure(0, weight=4) # Top Visualizations
        self.grid_rowconfigure(1, weight=0) # Control & Verification Ribbon
        self.grid_rowconfigure(2, weight=6) # Cycle-by-Cycle Trace Terminal

        # 1. TOP-LEFT PANEL: FPU TELEMETRY GRAPH
        self.graph_frame = ctk.CTkFrame(self, fg_color="#252526", corner_radius=8)
        self.graph_frame.grid(row=0, column=0, padx=(10, 5), pady=(10, 5), sticky="nsew")
        self.graph_frame.grid_rowconfigure(0, weight=1)
        self.graph_frame.grid_columnconfigure(0, weight=1)

        self.fig = Figure(figsize=(7, 3.8), dpi=100, facecolor="#252526")
        self.ax  = self.fig.add_subplot(111, facecolor="#1E1E1E")
        self.ax.set_title("Generated telemetry: FPGA EMA filter",
                          color="#39FF14", fontname="Consolas", fontsize=11, fontweight="bold")
        self.ax.set_xlabel("Packet Iteration (0 - 99)", color="#CCCCCC", fontname="Consolas", fontsize=9)
        self.ax.set_ylabel("Value", color="#CCCCCC", fontname="Consolas", fontsize=9)
        self.ax.tick_params(colors="#CCCCCC", labelsize=8)
        self.ax.grid(True, color="#333333", linestyle="--", linewidth=0.6)

        self.line_raw,  = self.ax.plot([], [], "--", color="#00FFFF", linewidth=1.3, label="Generated input")
        self.line_filt, = self.ax.plot([], [], "-",  color="#39FF14", linewidth=2.4, label="FPGA FPU EMA Filtered")
        self.ax.legend(loc="upper right", facecolor="#252526", edgecolor="#39FF14", labelcolor="#FFFFFF", fontsize=8)

        self.canvas = FigureCanvasTkAgg(self.fig, master=self.graph_frame)
        self.canvas.get_tk_widget().grid(row=0, column=0, sticky="nsew", padx=6, pady=6)

        # 2. TOP-RIGHT PANEL: CSR GAUGES + HOST VS FPGA PROOF CARD
        self.right_frame = ctk.CTkFrame(self, fg_color="#252526", corner_radius=8)
        self.right_frame.grid(row=0, column=1, padx=(5, 10), pady=(10, 5), sticky="nsew")
        self.right_frame.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self.gauge_ipc    = CircularGauge(self.right_frame, "LIVE IPC", 1.2, "", "#39FF14")
        self.gauge_dcache = CircularGauge(self.right_frame, "D-CACHE HIT", 100.0, "%", "#00FFFF")
        self.gauge_icache = CircularGauge(self.right_frame, "I-CACHE HIT", 100.0, "%", "#00FFFF")
        self.gauge_stalls = CircularGauge(self.right_frame, "PIPELINE STALLS", 5000.0, "", "#FF5555")

        self.gauge_ipc.grid(row=0, column=0, padx=4, pady=6)
        self.gauge_dcache.grid(row=0, column=1, padx=4, pady=6)
        self.gauge_icache.grid(row=0, column=2, padx=4, pady=6)
        self.gauge_stalls.grid(row=0, column=3, padx=4, pady=6)

        # Mathematical Proof & Edge-Case Verification Card
        self.proof_card = ctk.CTkFrame(self.right_frame, fg_color="#141414", corner_radius=6, border_width=1, border_color="#39FF14")
        self.proof_card.grid(row=1, column=0, columnspan=4, padx=10, pady=(4, 8), sticky="nsew")
        self.proof_card.grid_columnconfigure(0, weight=1)

        self.lbl_mode = ctk.CTkLabel(self.proof_card, text="MODE: Awaiting hardware telemetry",
                                     font=("Consolas", 12, "bold"), text_color="#00FFFF", anchor="w")
        self.lbl_mode.grid(row=0, column=0, padx=10, pady=(6, 2), sticky="ew")

        self.lbl_fpga_vs_host = ctk.CTkLabel(
            self.proof_card,
            text="FPGA Computed : 0x00000000 (0.000000)  |  Host Expected : 0x00000000 (0.000000)\n"
                 "Zbb CPOP Bits : 0                      |  RV32M Div Out : 0x00000001\n"
                 "Latest WB Reg : 0x00000000             |  VERIFICATION  : WAITING FOR STREAM...",
            font=("Consolas", 12), text_color="#FFFFFF", justify="left", anchor="w"
        )
        self.lbl_fpga_vs_host.grid(row=1, column=0, padx=10, pady=(2, 8), sticky="ew")

        self.mirror_frame=ctk.CTkFrame(self.right_frame,fg_color="#141414")
        self.mirror_frame.grid(row=2,column=0,columnspan=4,padx=10,pady=4,sticky="ew")
        self.mirror_labels={}
        for row,name in enumerate(("SW","LED")):
            ctk.CTkLabel(self.mirror_frame,text=name,width=36).grid(row=row,column=0)
            self.mirror_labels[name]=[]
            for bit in range(15,-1,-1):
                label=ctk.CTkLabel(self.mirror_frame,text=str(bit),width=25,height=20,fg_color="#333333",corner_radius=3)
                label.grid(row=row,column=16-bit,padx=2,pady=2)
                self.mirror_labels[name].append((bit,label))
        # 3. MIDDLE RIBBON: CONTROLS & STATUS
        self.ctrl_frame = ctk.CTkFrame(self, fg_color="#252526", corner_radius=8)
        self.ctrl_frame.grid(row=1, column=0, columnspan=2, padx=10, pady=4, sticky="ew")

        self.lbl_status = ctk.CTkLabel(self.ctrl_frame, text=" STATUS: LISTENING ON UART ",
                                       fg_color="#333333", text_color="#00FFFF",
                                       corner_radius=4, font=("Consolas", 12, "bold"))
        self.lbl_status.pack(side="left", padx=10, pady=6)

        self.port_menu = ctk.CTkComboBox(self.ctrl_frame, width=110,
            values=[p.device for p in serial.tools.list_ports.comports()] or [DEFAULT_PORT], command=self._select_port)
        self.port_menu.set(DEFAULT_PORT)
        self.port_menu.pack(side="left",padx=4)
        self.btn_pause = ctk.CTkButton(self.ctrl_frame, text="Pause Auto-Scroll: OFF",
                                       fg_color="#005577", hover_color="#0077AA",
                                       font=("Consolas", 12, "bold"), command=self._toggle_autoscroll)
        self.btn_pause.pack(side="left", padx=8, pady=6)

        self.btn_clear = ctk.CTkButton(self.ctrl_frame, text="Reset / Clear Run",
                                       fg_color="#444444", hover_color="#666666",
                                       font=("Consolas", 12), command=self._clear_dashboard)
        self.btn_clear.pack(side="left", padx=8, pady=6)

        self.btn_save = ctk.CTkButton(self.ctrl_frame, text="Save log", width=90, command=self._save_log)
        self.btn_save.pack(side="left", padx=4)

        # Demo Replay / Simulation Trigger (For testing or backup without board)
        self.btn_sim_flight = ctk.CTkButton(self.ctrl_frame, text="Synthetic flight",
                                            fg_color="#1F6F3E", hover_color="#288E4F",
                                            font=("Consolas", 12, "bold"),
                                            command=lambda: self._start_demo_sim(mode=0, cache_en=1, seed=0x32))
        # Synthetic previews are intentionally not exposed in the hardware demo toolbar.

        self.btn_sim_fault = ctk.CTkButton(self.ctrl_frame, text="Synthetic fault",
                                           fg_color="#8B2635", hover_color="#B33244",
                                           font=("Consolas", 12, "bold"),
                                           command=lambda: self._start_demo_sim(mode=3, cache_en=0, seed=0x03))


        # 4. BOTTOM PANEL: CYCLE-BY-CYCLE ARCHITECTURAL TRACE CONSOLE
        self.term_frame = ctk.CTkFrame(self, fg_color="#000000", corner_radius=8, border_width=1, border_color="#333333")
        self.term_frame.grid(row=2, column=0, columnspan=2, padx=10, pady=(4, 10), sticky="nsew")
        self.term_frame.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(self.term_frame, text="TRACE: CC 0–255 | PC/instruction = WB stage | below: permanent FPGA / HOST proof rows", font=("Consolas", 13)).grid(row=0, column=0, sticky="w", padx=12)
        self.term_frame.grid_columnconfigure(0, weight=1)

        self.terminal = ctk.CTkTextbox(self.term_frame, fg_color="#000000", text_color="#00FF00",
                                       font=("Consolas", 14), wrap="word", activate_scrollbars=True)
        self.terminal.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)

        # Configure color-coded syntax tags inside underlying tk.Text widget
        tb = self.terminal._textbox
        tb.tag_config("inst",   foreground="#E0E0E0")
        tb.tag_config("stall",  foreground="#FFAA00")
        tb.tag_config("refill", foreground="#00FFFF")
        tb.tag_config("verify", foreground="#39FF14")
        tb.tag_config("fault",  foreground="#FF4444")

    # -------------------------------------------------------------------------
    # CONTROLS & TERMINAL APPEND ENGINE
    # -------------------------------------------------------------------------
    def _close(self):
        self.running = False
        if self.serial_conn is not None:
            self.serial_conn.close()
        self.destroy()

    def _select_port(self,port):
        self.port_name = port
        self.source = "LIVE"
        if self.serial_conn is not None:
            self.serial_conn.close()
            self.serial_conn = None
        self._clear_dashboard()

    def _toggle_autoscroll(self):
        self.pause_autoscroll = not self.pause_autoscroll
        if self.pause_autoscroll:
            self.btn_pause.configure(text="Pause Auto-Scroll: ON (FROZEN)", fg_color="#CC6600")
        else:
            self.btn_pause.configure(text="Pause Auto-Scroll: OFF", fg_color="#005577")
            self.terminal.see("end")

    def _reset_readouts(self):
        for gauge in (self.gauge_ipc,self.gauge_dcache,self.gauge_icache,self.gauge_stalls):
            gauge.set_value(None)
        self.lbl_mode.configure(text="MODE: Awaiting hardware telemetry")
        self.lbl_fpga_vs_host.configure(text="Awaiting results and host verification")
        for labels in self.mirror_labels.values():
            for bit,label in labels: label.configure(fg_color="#333333")

    def _clear_dashboard(self):
        self.profile_records={}; self.run_stats=None; self.last_switches=None
        self.trace_previous=-1; self.trace_rows=0; self.trace_gap=False; self.trace_finished=False
        self.input_generation += 1
        while True:
            try:self.data_queue.get_nowait()
            except queue.Empty:break
        self.received.clear()
        self.failures = 0
        self.check_count = 0
        self.check_results = {}
        self.last_iter = -1
        self.prev_cycles = self.prev_instret = self.prev_dmiss = 0
        self.last_cache_rates=(None,None)
        self.hardware_status=None
        self.x_iters.clear()
        self.y_raw.clear()
        self.y_filt.clear()
        self.golden_model.reset()
        self.line_raw.set_data([], [])
        self.line_filt.set_data([], [])
        self.canvas.draw_idle()
        self.terminal.delete("1.0", "end")
        self.log_line_count = 0
        self._reset_readouts()
        self.lbl_status.configure(text=" STATUS: READY FOR NEXT RUN ", fg_color="#333333", text_color="#00FFFF")

    def _append_terminal(self, text: str, tag: str = "inst"):
        tb = self.terminal._textbox
        tb.insert("end", text + "\n", tag)
        self.log_line_count += 1
        if self.log_line_count > MAX_LOG_LINES:
            tb.delete("1.0", "200.0")
            self.log_line_count -= 199
        if not self.pause_autoscroll:
            tb.see("end")

    # -------------------------------------------------------------------------
    # SERIAL LISTENER & PARSER ENGINE
    # -------------------------------------------------------------------------
    def _start_serial_thread(self):
        def listener():
            pending = bytearray()
            while self.running:
                if self.source != "LIVE":
                    time.sleep(0.1)
                    continue
                try:
                    if self.serial_conn is None or not self.serial_conn.is_open:
                        self.serial_conn = serial.Serial(self.port_name, BAUD_RATE, timeout=0.2)
                        self.data_queue.put(("STATUS", f"CONNECTED TO {self.port_name} @ {BAUD_RATE} BAUD"))
                    generation=self.input_generation
                    chunk = self.serial_conn.read(max(1,min(4096,self.serial_conn.in_waiting)))
                    if self.source!="LIVE" or generation!=self.input_generation:
                        pending.clear()
                        continue
                    pending.extend(chunk)
                    while b"\n" in pending:
                        raw_line,_,pending = pending.partition(b"\n")
                        self.data_queue.put(("LINE",raw_line.decode("ascii",errors="replace").strip()))
                    if len(pending)>16384:
                        pending.clear()
                        self.data_queue.put(("LINE","[ERROR] Oversized serial line discarded"))
                except Exception:
                    if self.serial_conn is not None:
                        self.serial_conn.close()
                    self.serial_conn = None
                    pending.clear()
                    time.sleep(1.0)

        threading.Thread(target=listener, daemon=True).start()

    def _process_queue(self):
        try:
            for _ in range(40): # Process up to 40 messages per GUI frame
                msg_type, payload = self.data_queue.get_nowait()
                if msg_type == "STATUS":
                    self.lbl_status.configure(text=f" {payload} ", text_color="#00FFFF")
                elif msg_type == "LINE":
                    self._handle_uart_line(payload)
        except queue.Empty:
            pass
        self.after(25, self._process_queue)

    def _handle_uart_line(self, line: str):
        # 1. Check for Bounded Run Completion Sentinel
        if line == "DEMO_COMPLETE":
            self._finish_trace_window()
            self._show_final_summary()
            checks=self.__dict__.get("check_results",{})
            synthetic=self.source.startswith("SYNTHETIC")
            verified=(self.received==set(range(100)) and self.failures==0
                      and set(checks)==set(SELFTEST_EXPECTED) and not synthetic)
            color="#805500" if synthetic else "#1B5E20" if verified else "#8B2635"
            self.lbl_status.configure(text=f" {self.source}: {len(self.received)}/100 packets; {self.check_count}/57 checks; {self.failures} failures ",
                                      fg_color=color, text_color="#FFFFFF")
            self._append_terminal("================================================================================", "verify")
            self._append_terminal("[END] " + ("Synthetic preview only; no hardware verification." if synthetic else
                "Verified record coverage; observe board LED0 for hardware completion." if verified else
                "INCOMPLETE OR FAILED verification: require all 100 packets and 57 unique correct checks."), "verify" if verified else "fault")
            return

        if line.startswith("CHECK,"):
            parts=line.split(",")
            if len(parts)!=4 or any(not re.fullmatch(r"[0-9A-Fa-f]{8}",v) for v in parts[2:]):
                self.failures+=1
                self._append_terminal("[PARSE ERROR] Invalid hardware self-test record", "fault")
                return
            name=parts[1]; actual,declared=(int(v,16) for v in parts[2:])
            checks=self.__dict__.setdefault("check_results",{})
            reference=SELFTEST_EXPECTED.get(name)
            allowed=reference if isinstance(reference,tuple) else (reference,)
            match=name not in checks and reference is not None and actual==declared and actual in allowed
            checks[name]=actual
            self.check_count=len(checks)
            if not match:self.failures+=1
            self._append_terminal(f"[CHECK] {name} | FPGA=0x{actual:08X} | Host reference={reference} | {'PASS' if match else 'FAIL'}", "verify" if match else "fault")
            return
        # 2. Check for Telemetry CSV Line
        if line.startswith("CSV,"):
            parts = line.split(",")
            if len(parts) != 12 or any(not re.fullmatch(r"[0-9a-fA-F]{8}",v) for v in parts[1:]):
                self.failures += 1
                self._append_terminal("[PARSE ERROR] Expected CSV plus exactly 11 eight-digit hex fields", "fault")
                return
            try:
                iter_idx   = int(parts[1], 16)
                sw_val     = int(parts[2], 16)
                self.last_switches=sw_val
                raw_hex    = parts[3].upper()
                filt_hex   = parts[4].upper()
                zbb_val    = int(parts[5], 16)
                div_hex    = parts[6].upper()
                cycles     = int(parts[7], 16)
                instret    = int(parts[8], 16)
                dmiss      = int(parts[9], 16)
                stalls     = int(parts[10], 16)
                wb_hex     = parts[11].upper()

                if not 0 <= iter_idx < 100 or iter_idx != self.last_iter + 1:
                    raise ValueError("Out-of-order, duplicate, or missing packet")
                self.last_iter = iter_idx
                self.received.add(iter_idx)
                if iter_idx == 0:
                    self.x_iters.clear()
                    self.y_raw.clear()
                    self.y_filt.clear()
                    self.golden_model.reset()
                    self.lbl_status.configure(text=" STATUS: EXECUTING TELEMETRY RUN... ",
                                              fg_color="#004D40", text_color="#00FFFF")

                if iter_idx == 0:
                    enabled=(sw_val>>13)&1
                    cache_expected={"CACHE_SPATIAL_MISSES":1 if enabled else 4,
                                    "ICACHE_HIT_OBSERVED":enabled,"DCACHE_HIT_OBSERVED":enabled}
                    for name,value in cache_expected.items():
                        checks=self.__dict__.get("check_results",{})
                        if name in checks and checks[name]!=value:
                            self.failures+=1
                            self._append_terminal(f"[CHECK FAIL] {name}: inconsistent with packet-zero cache setting", "fault")

                # Host Golden Model Verification
                exp_hex, exp_cpop, desc = self.golden_model.step(iter_idx, sw_val, raw_hex)
                raw_f  = HostGoldenModel.hex_to_float(raw_hex)
                filt_f = HostGoldenModel.hex_to_float(filt_hex)
                exp_f  = HostGoldenModel.hex_to_float(exp_hex)

                # Plot finite values on Matplotlib graph
                plot_raw  = float("nan") if (math.isnan(raw_f) or math.isinf(raw_f)) else raw_f
                plot_filt = float("nan") if (math.isnan(filt_f) or math.isinf(filt_f)) else filt_f

                self.x_iters.append(iter_idx)
                self.y_raw.append(plot_raw)
                self.y_filt.append(plot_filt)

                self.line_raw.set_data(self.x_iters, self.y_raw)
                self.line_filt.set_data(self.x_iters, self.y_filt)
                self.ax.relim()
                self.ax.autoscale_view()
                self.canvas.draw_idle()

                # Update Hardware CSR Gauges
                d_cyc = (cycles-self.prev_cycles)&0xFFFFFFFF
                d_inst = (instret-self.prev_instret)&0xFFFFFFFF
                self.prev_cycles,self.prev_instret,self.prev_dmiss=cycles,instret,dmiss
                ipc_val=d_inst/d_cyc if d_cyc else 0.0
                # The fixed CSV carries no access denominators or I-cache misses.
                d_hit,i_hit=getattr(self,"last_cache_rates",(None,None))

                self.gauge_ipc.set_value(ipc_val)
                self.gauge_dcache.set_value(d_hit)
                self.gauge_icache.set_value(i_hit)
                self.gauge_stalls.set_value(stalls)

                # Compare FPGA vs Host Golden Model
                expected_raw=int(exp_hex,16) if ((sw_val>>14)&3)==3 else expected_input_bits(iter_idx)
                is_match = (filt_hex == exp_hex and zbb_val == exp_cpop
                            and int(div_hex,16)==expected_integer_result(iter_idx,sw_val)
                            and int(raw_hex,16)==expected_raw)
                if not is_match: self.failures += 1
                status_str = "EXACT BIT MATCH (PASS)" if is_match else "FAIL: BIT MISMATCH"

                self.lbl_mode.configure(
                    text=f"MODE: {({0: 'FLIGHT', 1: 'PROFILER', 2: 'STRESS', 3: 'DIAGNOSTIC'}[(sw_val>>14)&3])} | {desc} | BP: {'BYPASS' if sw_val & 0x200 else 'ON'} | SW[15:0]: 0x{sw_val:04X} | "+(f"IF PC: 0x{self.hardware_status[2]:08X}" if getattr(self,"hardware_status",None) else "Awaiting hardware trace status")
                )
                self.lbl_fpga_vs_host.configure(
                    text=f"FPGA Computed : 0x{filt_hex} ({filt_f:10.5f})  |  Host Expected : 0x{exp_hex} ({exp_f:10.5f})\n"
                         f"Zbb CPOP Bits : {zbb_val:<2} (Host: {exp_cpop:<2})             |  RV32M Div Out : 0x{div_hex}\n"
                         f"Latest WB Reg : 0x{wb_hex}                    |  VERIFICATION  : {status_str}"
                )

                proof_kind = "ZBB RESULT" if (sw_val>>14)==3 and (sw_val&255) in (10,11) else "INTEGER RESULT" if (sw_val>>14)==3 and (sw_val&255) in (8,9) else "FPU"
                # Retain every packet's evidence so it can be reviewed after completion.
                self._append_terminal(f"[{proof_kind} #{iter_idx:02d}] FPGA={filt_hex} | HOST={exp_hex} | {'PASS' if filt_hex==exp_hex else 'FAIL'}", "verify" if filt_hex==exp_hex else "fault")
                self._append_terminal(f"[ZBB #{iter_idx:02d}] CPOP FPGA={zbb_val} HOST={exp_cpop} | INT FPGA={div_hex} HOST={expected_integer_result(iter_idx,sw_val):08X} | {'PASS' if is_match else 'FAIL'}", "verify" if is_match else "fault")
            except Exception as exc:
                self.failures += 1
                self._append_terminal(f"[PARSE ERROR] {exc} -> {line}", "fault")
            return

        if line.startswith("RUN_STATS,"):
            fields=line.split(",")
            if len(fields)!=5 or any(not re.fullmatch(r"[0-9A-Fa-f]{8}",v) for v in fields[1:]):
                self.failures+=1
                self._append_terminal("[RUN STATS ERROR] "+line,"fault")
            else:
                self.run_stats=tuple(int(v,16) for v in fields[1:])
            return

        if line.startswith("PROFILE,"):
            fields=line.split(",")
            expected={"REV8_WINDOW":1,"DCACHE_MISS_PENALTY":9,"DCACHE_HIT_SERVICE":1,"FMUL_WINDOW":4,"FDIV_WINDOW":15,"DIV_WINDOW":32}
            try:
                if len(fields)!=3 or fields[1] not in expected or not re.fullmatch(r"[0-9A-Fa-f]{8}",fields[2]):
                    raise ValueError("Invalid timing record")
                name=fields[1]; value=int(fields[2],16)
                self.__dict__.setdefault("profile_records",{})[name]=value
                status=self.__dict__.get("hardware_status")
                sw=self.__dict__.get("last_switches")
                if sw is None and status is not None:sw=status[0]
                eligible=sw is not None and (sw&0xE000)==0x6000
                reference=expected.get(name) if eligible else None
                match=value==reference if reference is not None else None
                if match is False:self.failures+=1
                self._append_terminal(f"[TIMING] {name}: {value} cycles | expected={reference if reference is not None else 'unverified configuration'} | {'PASS' if match else 'FAIL' if match is False else 'MEASURED'}", "fault" if match is False else "verify")
            except (ValueError,IndexError):
                self.failures+=1;self._append_terminal("[PROFILE ERROR] "+line,"fault")
            return

        metadata=re.search(r"SW=([0-9A-Fa-f]{4}) LED=([0-9A-Fa-f]{4}) IFPC=([0-9A-Fa-f]{8}) I_HIT=([0-9A-Fa-f]{8}) I_MISS=([0-9A-Fa-f]{8}) D_HIT=([0-9A-Fa-f]{8}) D_MISS=([0-9A-Fa-f]{8})",line)
        if metadata:
            sw,led,pc,ih,im,dh,dm=(int(v,16) for v in metadata.groups())
            self.hardware_status=(sw,led,pc)
            d_rate=100*dh/(dh+dm) if dh+dm else None
            i_rate=100*ih/(ih+im) if ih+im else None
            self.last_cache_rates=(d_rate,i_rate)
            self.gauge_dcache.set_value(d_rate)
            self.gauge_icache.set_value(i_rate)
            for name,bits in (("SW",sw),("LED",led)):
                for bit,label in getattr(self,"mirror_labels",{}).get(name,[]):
                    label.configure(fg_color="#1B7D43" if bits&(1<<bit) else "#333333")
        trace = re.search(r"\[CC=(\d+)\].*?PC: 0x([0-9A-Fa-f]{8}).*?INST: 0x([0-9A-Fa-f]{8})", line)
        if trace:
            cc, pc, inst = int(trace[1]), trace[2], int(trace[3],16)
            if cc >= 256:
                self._finish_trace_window()
                return
            previous = self.__dict__.get("trace_previous",-1)
            if cc != previous + 1:
                self.trace_gap = True
                self._append_terminal(f"[TRACE GAP] expected CC {previous+1}, received {cc}", "fault")
            if previous == -1:
                self._append_terminal("[TRACE] 256 active cycles from reset. IF PC is the current fetch address; WB instruction is decoded separately. Stall flags describe concurrent pipeline activity.", "verify")
            self.trace_previous = cc
            self.trace_rows = self.__dict__.get("trace_rows",0)+1
            event = re.search(r"EVENT: ([0-9A-Fa-f]{4})",line)
            bits = int(event[1],16) if event else 0
            reasons = []
            if bits & 0x8000:
                for mask, label in [(0x4000,"load-use"),(0x2000,"D-cache miss/bypass"),(0x1000,"I-cache miss/bypass"),(0x0400,"FPU busy"),(0x0200,"multiply/divide activity")]:
                    if bits & mask: reasons.append(label)
                note = "STALL | active: " + (", ".join(reasons) or "pipeline hold")
            else: note = "RUN"
            if bits & 0x0800: note += " | branch redirect"
            decoded = disassemble(inst) if "[VALID=1]" in line else "bubble (no valid WB instruction)"
            fetch_pc=metadata[3].upper() if metadata else "unavailable (legacy trace)"
            self._append_terminal(f"CC {cc:06d} | IF PC {fetch_pc} | WB instruction: {decoded} | {note}", "stall" if bits & 0x8000 else "inst")
            if cc == 255: self._finish_trace_window()
            return
        self._append_terminal(line, "inst")

    def _show_final_summary(self):
        profiles=self.__dict__.get("profile_records",{})
        if profiles:
            self._append_terminal("[PROFILER FINAL TIMING WINDOWS]", "verify")
            for name,value in profiles.items():
                self._append_terminal(f"  {name}: {value} cycles", "verify")
            if len(profiles)!=6:
                self.failures+=1
                self._append_terminal("[PROFILER] Incomplete: expected six timing records.", "fault")
        elif ((self.__dict__.get("last_switches") or 0)>>14)&3==1:
            self.failures+=1
            self._append_terminal("[PROFILER] No timing records received. Rebuild firmware/bitstream and reset in profiler mode.","fault")
        stats=self.__dict__.get("run_stats")
        if stats is None:return
        sw,cycles,instret,changed=stats
        ipc=instret/cycles if cycles else 0
        mode="BYPASS" if sw&0x200 else "ON"
        self._append_terminal(f"[RUN TOTAL] BP {mode} | active core cycles={cycles} | retired={instret} | IPC={ipc:.4f} (before final report)", "verify")
        if changed or self.source.startswith("SYNTHETIC") or self.failures or self.received!=set(range(100)) or set(self.__dict__.get("check_results",{}))!=set(SELFTEST_EXPECTED):
            self._append_terminal("[BP COMPARISON] Run excluded: require a complete, passing run with unchanged switches.","fault")
            return
        history=self.__dict__.setdefault("bp_runs",{})
        key=(self.source,self.__dict__.get("port_name",""),sw&~0x200)
        pair=history.setdefault(key,{})
        pair[bool(sw&0x200)]=(cycles,instret)
        if len(pair)==2:
            on,off=pair[False],pair[True]
            on_ipc=on[1]/on[0] if on[0] else 0
            off_ipc=off[1]/off[0] if off[0] else 0
            self._append_terminal(f"[BP COMPARISON] ON: {on[0]} cycles, IPC {on_ipc:.4f} | BYPASS: {off[0]} cycles, IPC {off_ipc:.4f} | bypass extra cycles={off[0]-on[0]:+d} | IPC gain={on_ipc-off_ipc:+.4f}","verify")
        else:
            self._append_terminal("[BP COMPARISON] Keep other switches unchanged; clear host, toggle SW9 and reset board for the second run.","verify")

    def _finish_trace_window(self):
        if self.__dict__.get("trace_finished",False): return
        self.trace_finished=True
        complete=self.__dict__.get("trace_rows",0)==256 and not self.__dict__.get("trace_gap",False)
        self._append_terminal("[TRACE WINDOW] " + ("256/256 consecutive cycles received. Window complete; processor continues below with proof records." if complete else "Incomplete window. Connect before board reset and use the updated bitstream."), "verify" if complete else "fault")

    def _save_log(self):
        from tkinter import filedialog
        path=filedialog.asksaveasfilename(defaultextension=".txt",filetypes=[("Text log","*.txt")])
        if path:
            with open(path,"w",encoding="utf-8") as stream: stream.write(self.terminal.get("1.0","end"))

    # -------------------------------------------------------------------------
    # SYNTHETIC UI PREVIEW (NOT RTL SIMULATION OR HARDWARE EVIDENCE)
    # -------------------------------------------------------------------------
    def _start_demo_sim(self, mode: int, cache_en: int, seed: int):
        if self.sim_running:
            return
        self.sim_running = True
        self.source = "SYNTHETIC — NOT HARDWARE VERIFICATION"
        self._clear_dashboard()

        generation=self.input_generation
        def run_sim():
            sw_val = ((mode & 0x3) << 14) | ((cache_en & 0x1) << 13) | (seed & 0xFF)
            cc = 0
            ema_f = 0.0
            alpha = HostGoldenModel.f32(seed / 255.0)
            one_m = HostGoldenModel.f32(1.0 - alpha)
            cycles_total  = 10
            instret_total = 8
            dmiss_total   = 0
            stalls_total  = 2

            for i in range(100):
                if not self.running or generation!=self.input_generation: break
                raw_hex = f"{expected_input_bits(i):08X}"
                raw_f = HostGoldenModel.hex_to_float(raw_hex)

                if mode == 3:
                    raw_hex  = "7FC00000" if seed == 0x03 else "7F800000"
                    filt_hex = raw_hex
                    div_hex  = "FFFFFFFF"
                else:
                    ema_f = raw_f if i == 0 else HostGoldenModel.f32(HostGoldenModel.f32(alpha * raw_f) + HostGoldenModel.f32(one_m * ema_f))
                    filt_hex = HostGoldenModel.float_to_hex(ema_f)
                    div_hex  = f"{expected_integer_result(i,sw_val):08X}"

                cpop_val = HostGoldenModel.zbb_cpop(int(raw_hex, 16))

                instret_total += 12
                if (i % 4 == 0) or (cache_en == 0):
                    dmiss_total  += 1
                    stalls_total += 11
                    cycles_total += 23
                else:
                    stalls_total += 1
                    cycles_total += 13

                csv_msg = (
                    f"CSV,{i:08X},{sw_val:08X},{raw_hex},{filt_hex},{cpop_val:08X},"
                    f"{div_hex},{cycles_total:08X},{instret_total:08X},{dmiss_total:08X},"
                    f"{stalls_total:08X},{filt_hex}"
                )
                self.data_queue.put(("LINE", csv_msg))
                time.sleep(0.035)


            if self.running and generation==self.input_generation:
                self.data_queue.put(("LINE", "DEMO_COMPLETE"))
            self.sim_running = False

        threading.Thread(target=run_sim, daemon=True).start()


if __name__ == "__main__":
    app = RISCVTelemetryDashboard()
    app.mainloop()
