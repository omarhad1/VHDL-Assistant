import re
from decimal import Decimal, InvalidOperation

IDENT = r"[A-Za-z][A-Za-z0-9_]*"
TOKENS = re.compile(r'"(?:[^"\n]|"")*"|\'[^\n]\'|--[^\n]*|[();]')


def read_interface(text, start):
    """Read a generic or port block, including nested parentheses."""
    depth = 1
    declarations = []
    begin = start

    for token in TOKENS.finditer(text, start):
        value = token.group()
        if value == "(":
            depth += 1
        elif value == ")":
            depth -= 1

        if (value == ";" and depth == 1) or depth == 0:
            declarations.append(text[begin:token.start()].strip())
            begin = token.end()
            if depth == 0:
                break
    else:
        raise ValueError("Missing closing parenthesis.")

    interfaces = []
    for declaration in declarations:
        if declaration:
            match = re.match(
                rf"(?:constant\s+|signal\s+|variable\s+|file\s+)?"
                rf"({IDENT}(?:\s*,\s*{IDENT})*)\s*:\s*(.+)$",
                declaration, re.I | re.S
            )
            if not match:
                raise ValueError(f"Unsupported declaration: {declaration}")
            for name in match.group(1).split(","):
                interfaces.append((name.strip(), match.group(2).strip()))

    return interfaces, begin


def parse_entity(text):
    text = TOKENS.sub(lambda m: "" if m.group().startswith("--") else m.group(), text)
    entity = re.search(rf"\bentity\s+({IDENT})\s+is\b", text, re.I)
    if not entity:
        raise ValueError("No VHDL entity found.")

    interfaces = {}
    remaining = text[entity.end():]

    while True:
        match = re.match(r"\s*(generic|port)\s*\(", remaining, re.I)
        if not match:
            break
        kind = match.group(1).lower()
        interfaces[kind], end = read_interface(remaining, match.end())
        remaining = remaining[end:].lstrip()
        if not remaining.startswith(";"):
            raise ValueError("Missing semicolon after interface block.")
        remaining = remaining[1:]

    return entity.group(1), interfaces


def generate_port_map(text, instance="UUT_1", library="work", automatic=False, component=False):
    entity, interfaces = parse_entity(text)
    for name in ((instance,) if component else (instance, library)):
        if not re.fullmatch(IDENT, name) or name.endswith("_") or "__" in name:
            raise ValueError(f"Invalid VHDL name: {name}")

    result = f"{instance} : {entity}" if component else f"{instance} : entity {library}.{entity}"
    for kind, declarations in interfaces.items():
        names = [name for name, _ in declarations]
        if names:
            width = max(map(len, names))
            lines = [
                f"        {name:<{width}} => {name if automatic else ''}"
                for name in names
            ]
            result += f"\n    {kind} map (\n"
            result += ",\n".join(lines) + "\n    )"

    return result + ";"


def generate_component(text):
    entity, interfaces = parse_entity(text)
    lines = [f"component {entity} is"]

    for kind in ("generic", "port"):
        declarations = interfaces.get(kind, [])
        if declarations:
            width = max(len(name) for name, _ in declarations)
            lines.append(f"    {kind} (")
            lines.append(";\n".join(
                f"        {name:<{width}} : {declaration}"
                for name, declaration in declarations
            ))
            lines.append("    );")

    lines.append("end component;")
    return "\n".join(lines)


def generate_component_port_map(text, instance="UUT_1", automatic=False):
    declaration = generate_component(text)
    instantiation = generate_port_map(text, instance, automatic=automatic, component=True)
    return ("-- Component declaration (before begin)\n" + declaration
            + "\n\n-- Component instantiation (after begin)\n" + instantiation)


def split_default(declaration):
    """Separate a subtype from its optional default expression."""
    depth = 0
    for token in re.finditer(r'"(?:[^"\n]|"")*"|\'[^\n]\'|[()]|:=', declaration):
        value = token.group()
        if value == "(":
            depth += 1
        elif value == ")":
            depth -= 1
        elif value == ":=" and depth == 0:
            return declaration[:token.start()].strip(), declaration[token.end():].strip()
    return declaration.strip(), None


def clock_candidates(interfaces):
    candidates = []
    for name, declaration in interfaces.get("port", []):
        subtype, _ = split_default(declaration)
        if re.fullmatch(r"(?:in\s+)?(?:std_logic|std_ulogic|bit)", subtype, re.I):
            candidates.append(name)
    return candidates


def generate_signals(text):
    _, interfaces = parse_entity(text)
    ports = interfaces.get("port", [])
    if not ports:
        raise ValueError("No ports found in this entity.")

    width = max(len(name) + 2 for name, _ in ports)
    lines = []
    for name, declaration in ports:
        # Remove the port direction, then any default value.
        subtype = re.sub(r"^(inout|in|out|buffer|linkage)\b\s*", "", declaration, flags=re.I)
        subtype, _ = split_default(subtype)
        if not subtype:
            raise ValueError(f"Missing type for port: {name}")
        lines.append(f"signal {name + '_i':<{width}} : {subtype};")

    return "\n".join(lines)


def generate_testbench(text, clock="", frequency=125, library="work", generic_values=None):
    """Generate a testbench skeleton with optional clock and generic values."""
    entity, interfaces = parse_entity(text)
    if not re.fullmatch(IDENT, library) or library.endswith("_") or "__" in library:
        raise ValueError(f"Invalid VHDL library: {library}")
    generics = interfaces.get("generic", [])
    ports = interfaces.get("port", [])
    values = generic_values or {}
    used = {name.lower() for name, _ in generics + ports}

    def unique(name):
        while name.lower() in used:
            name += "_tb"
        used.add(name.lower())
        return name

    tb = unique("TB_" + entity)
    period_name = unique("CLK_PERIOD")
    instance = unique("UUT")
    stimulus = unique("stimulus")
    clocks = {name.lower(): name for name in clock_candidates(interfaces)}
    if clock:
        if clock.lower() not in clocks:
            raise ValueError("Select a scalar input clock (std_logic, std_ulogic or bit).")
        clock = clocks[clock.lower()]
        try:
            freq = Decimal(str(frequency))
            if not freq.is_finite() or freq <= 0:
                raise ValueError
            half_fs = round(Decimal(500_000_000) / freq)
            if not 1 <= half_fs <= (2**63 - 1) // 2:
                raise ValueError
        except (InvalidOperation, ArithmeticError, ValueError):
            raise ValueError("Enter a positive clock frequency in MHz within the VHDL time range.")
        period = format(Decimal(2 * half_fs) / Decimal(1_000_000), "f")
    context = ["library IEEE;", "use IEEE.STD_LOGIC_1164.ALL;", "use IEEE.NUMERIC_STD.ALL;"]
    if library.lower() not in ("work", "ieee", "std"):
        context.append(f"library {library};")
    # Preserve ordinary library/use clauses from the entity context.
    clean = TOKENS.sub(lambda m: "" if m.group().startswith("--") else m.group(), text)
    prefix = re.split(r"\bentity\s+" + IDENT + r"\s+is\b", clean, maxsplit=1, flags=re.I)[0]
    for clause in re.findall(r"\b(?:library|use)\s+[^;]+;", prefix, re.I):
        clause = " ".join(clause.split())
        if clause.lower() not in {line.lower() for line in context}:
            context.append(clause)
    lines = context + ["", f"entity {tb} is", f"end {tb};", "",
                       f"architecture Behavioral of {tb} is", ""]
    for name, declaration in generics:
        subtype, default = split_default(declaration)
        subtype = re.sub(r"^in\b\s*", "", subtype, flags=re.I)
        value = values.get(name, default)
        if not value:
            raise ValueError(f"Enter a value for generic {name}.")
        lines.append(f"    constant {name} : {subtype} := {value};")
    if generics:
        lines.append("")
    for name, declaration in ports:
        direction = re.match(r"^(inout|in|out|buffer|linkage)\b\s*", declaration, re.I)
        mode = direction.group(1).lower() if direction else "in"
        subtype, default = split_default(declaration[direction.end():] if direction else declaration)
        initial = None
        if name == clock:
            initial = "'0'"
        elif mode == "in":
            initial = default
            if initial is None and subtype.lower() in ("std_logic", "std_ulogic", "bit"):
                initial = "'0'"
        lines.append(f"    signal {name} : {subtype}" + (f" := {initial}" if initial else "") + ";")
    if clock:
        lines.extend(["", f"    constant {period_name} : time := {period} ns;"])
    lines.extend(["", "begin", "", *["    " + line for line in
                  generate_port_map(text, instance, library, automatic=True).splitlines()], ""])
    if clock:
        lines.extend([f"    {clock} <= not {clock} after {period_name} / 2;", ""])
    lines.extend([f"    {stimulus} : process", "    begin", "        -- Add your stimulus here"])
    if clock:
        lines.append(f"        wait for {period_name};")
    lines.extend(["        wait;", "    end process;", "", "end Behavioral;"])
    return "\n".join(lines)


# Each circuit lists its configurable fields (key, label, default).
HARDWARE = {
    "Counter": ("Counter", [("modulo", "Modulo", "60"), ("reset", "Synchronous reset", True), ("enable", "Clock enable", True)]),
    "Clock Enable": ("Clock_Enable", [("clock", "Input clock (Hz)", "125000000"), ("frequency", "Output pulse rate (Hz)", "1000")]),
    "Clock Divider": ("Clock_Divider", [("clock", "Input clock (Hz)", "125000000"), ("frequency", "Output clock (Hz)", "1000"), ("reset", "Synchronous reset", True)]),
    "PWM": ("PWM_Generator", [("clock", "Input clock (Hz)", "125000000"), ("frequency", "PWM frequency (Hz)", "1000"), ("bits", "Duty resolution (bits)", "8")]),
    "Multiplexer": ("Multiplexer", [("inputs", "Number of inputs", "4"), ("bits", "Data width (bits)", "8")]),
    "Register": ("Data_Register", [("bits", "Data width (bits)", "8"), ("reset", "Synchronous reset", True), ("enable", "Clock enable", True)]),
    "Edge Detector": ("Edge_Detector", [("edge", "Edge", ("Rising", "Falling", "Both"))]),
    "Shift Register": ("Shift_Register", [("bits", "Data width (bits)", "8"), ("direction", "Direction", ("Left", "Right"))]),
    "Synchronizer": ("Synchronizer", [("stages", "Number of stages", "2")]),
    "LFSR": ("LFSR", [("bits", "Data width (bits)", "8"), ("taps", "Tap indices (0 = LSB)", "7,5,4,3")]),
    "UART TX": ("UART_TX", [("clock", "Input clock (Hz)", "125000000"), ("baud", "Baud rate", "115200")]),
    "Demultiplexer": ("Demultiplexer", [("outputs", "Number of outputs", "4"), ("bits", "Data width (bits)", "8")]),
    "Decoder": ("Binary_Decoder", [("bits", "Input width (bits)", "3")]),
    "Encoder": ("Binary_Encoder", [("inputs", "Number of inputs", "8")]),
    "Priority Encoder": ("Priority_Encoder", [("inputs", "Number of inputs", "8")]),
    "FIFO": ("Sync_FIFO", [("bits", "Data width (bits)", "8"), ("depth", "Depth", "16")]),
    "RAM": ("Sync_RAM", [("bits", "Data width (bits)", "8"), ("depth", "Depth", "256")]),
    "ROM": ("Sync_ROM", [("bits", "Data width (bits)", "8"), ("values", "Decimal contents (comma-separated)", "0,1,2,3")]),
    "Debouncer": ("Debouncer", [("clock", "Input clock (Hz)", "125000000"), ("ms", "Stable time (ms)", "10")]),
    "UART RX": ("UART_RX", [("clock", "Input clock (Hz)", "125000000"), ("baud", "Baud rate", "115200")]),
    "SPI Master": ("SPI_Master", [("clock", "Input clock (Hz)", "125000000"), ("frequency", "SPI clock (Hz)", "1000000"), ("bits", "Frame width (bits)", "8")]),
    "I2C Master": ("I2C_Master", [("clock", "Input clock (Hz)", "125000000"), ("frequency", "Bus clock (Hz)", "100000")]),
    "BCD to 7 Segment": ("BCD_7seg", [("polarity", "Display type", ("Common cathode", "Common anode"))]),
    "Binary to BCD": ("Binary_to_BCD", [("bits", "Binary width (bits)", "8")]),
    "Quadrature Decoder": ("Quadrature_Decoder", [("bits", "Counter width (bits)", "16")]),
    "FIR Filter": ("FIR_Filter", [("bits", "Input width (bits)", "8"), ("coefficients", "Integer coefficients (comma-separated)", "1,2,1")]),
    "PI Controller": ("PI_Controller", [("bits", "Error/output width (bits)", "16"), ("gain_bits", "Gain width (bits)", "16"), ("fraction", "Gain fractional bits", "8"), ("kp", "Kp scaled integer", "128"), ("ki", "Ki scaled integer", "16")]),
    "ALU": ("ALU", [("bits", "Data width (bits)", "8")]),
    "Watchdog Timer": ("Watchdog_Timer", [("cycles", "Timeout (clock cycles)", "1000")]),
    "Adder": ("Adder", [("bits", "Operand width (bits)", "8"), ("carry", "Carry input", True)]),
    "Half Adder": ("Half_Adder", []),
    "Multiplier": ("Multiplier", [("a_bits", "A width (bits)", "8"), ("b_bits", "B width (bits)", "8"), ("signed", "Signed operands", False)]),
}


HARDWARE_DESCRIPTIONS = {
    'Counter': 'Counts clock cycles from zero to modulo - 1, then wraps back to zero.',
    'Clock Enable': 'Generates a one-clock-cycle enable pulse at a selected rate without creating a new clock.',
    'Clock Divider': 'Generates a slower clock by toggling the output at regular intervals (50% duty cycle).',
    'PWM': 'Generates a periodic digital signal with an adjustable duty cycle, useful for motor or LED control.',
    'Multiplexer': 'Selects one of several input data buses and forwards it to a single output.',
    'Register': 'Stores a multi-bit value on a rising clock edge, with optional reset and enable.',
    'Edge Detector': 'Generates a one-cycle pulse when a synchronous input changes on the selected edge.',
    'Shift Register': 'Shifts stored bits left or right on each clock cycle, inserting a new serial bit.',
    'Synchronizer': 'Synchronizes a single asynchronous bit using cascaded flip-flops to reduce metastability risk.',
    'LFSR': 'Generates a pseudo-random bit sequence using a shift register with XOR feedback.',
    'UART TX': 'Transmits bytes over an asynchronous serial link using the 8N1 frame format.',
    'Demultiplexer': 'Routes a single input data bus to one selected output; other outputs are zero.',
    'Decoder': 'Converts a binary input into a one-hot output with one active bit.',
    'Encoder': 'Converts a one-hot input into the binary index of its active bit.',
    'Priority Encoder': 'Returns the binary index of the highest active input when several inputs are asserted.',
    'FIFO': 'Buffers data in first-in, first-out order using a single clock and full/empty flags.',
    'RAM': 'Stores data at selectable addresses with synchronous reads and writes.',
    'ROM': 'Stores predefined constant values that can be read by address on a clock edge.',
    'Debouncer': 'Filters mechanical switch bounce by requiring a stable input for a specified duration.',
    'UART RX': 'Receives 8N1 serial frames and reports received bytes and framing errors.',
    'SPI Master': 'Exchanges serial data with an SPI peripheral using mode 0 and a configurable frame width.',
    'I2C Master': 'Writes one data byte to a 7-bit I2C device address using open-drain bus signals.',
    'BCD to 7 Segment': 'Converts a BCD digit (0 to 9) into seven-segment display control signals.',
    'Binary to BCD': 'Converts an unsigned binary value into decimal digits encoded in BCD using double dabble.',
    'Quadrature Decoder': 'Tracks position and direction from two quadrature encoder signals using x4 decoding.',
    'FIR Filter': 'Applies a finite impulse response filter to successive samples using configurable integer coefficients.',
    'PI Controller': 'Computes proportional and integral control terms with fixed-point gains and saturation.',
    'ALU': 'Performs arithmetic, logical and shift operations selected by an operation code.',
    'Watchdog Timer': 'Asserts a timeout if the circuit is not periodically refreshed before a set number of cycles.',
    'Adder': 'Adds two unsigned multi-bit operands with an optional carry input and a carry output.',
    'Half Adder': 'Adds two single bits using XOR for the sum and AND for the carry.',
    'Multiplier': 'Multiplies two signed or unsigned operands and returns the full-width product.',
}


def generate_hardware(kind, name, parameters=None):
    """Generate a standalone synthesizable VHDL entity and RTL architecture."""
    if kind not in HARDWARE:
        raise ValueError("Select a hardware circuit.")
    reserved = set("abs access after alias all and architecture array assert assume assume_guarantee attribute begin block body buffer bus case component configuration constant context cover default disconnect downto else elsif end entity exit fair file for force function generate generic group guarded if impure in inertial inout is label library linkage literal loop map mod nand new next nor not null of on open or others out package parameter port postponed procedure process property protected pure range record register reject release rem report restrict restrict_guarantee return rol ror select sequence severity shared signal sla sll sra srl strong subtype then to transport type unaffected units until use variable vmode vprop vunit wait when while with xnor xor".split())
    if not re.fullmatch(IDENT, name) or name.endswith("_") or "__" in name or name.lower() in reserved:
        raise ValueError("Enter a valid, non-reserved VHDL entity name.")

    p = {key: default[0] if isinstance(default, tuple) else default
         for key, _, default in HARDWARE[kind][1]}
    p.update(parameters or {})

    def integer(key, minimum=1, maximum=2**31 - 1):
        try:
            value = int(str(p[key]))
            if minimum <= value <= maximum:
                return value
        except (ValueError, TypeError):
            pass
        raise ValueError(f"{key}: enter an integer from {minimum} to {maximum}.")

    def choice(key, options):
        if p[key] not in options:
            raise ValueError(f"Invalid {key}.")
        return p[key]

    def divider(clock, target):
        if target > clock:
            raise ValueError("Requested frequency exceeds the available clock rate.")
        return (clock + target // 2) // target

    def clocked_ports(extra, reset=True, enable=False):
        return (["clk : in std_logic"] + (["rst : in std_logic"] if reset else [])
                + (["en : in std_logic"] if enable else []) + extra)

    def process(action, reset_action=None, enable=False):
        lines = ["process (clk)", "begin", "    if rising_edge(clk) then"]
        indent = "        "
        if reset_action is not None:
            lines += [indent + "if rst = '1' then"]
            lines += [indent + "    " + line for line in reset_action]
            lines += [indent + "else"]
            indent += "    "
        if enable:
            lines += [indent + "if en = '1' then"]
            indent += "    "
        lines += [indent + line for line in action]
        if enable:
            indent = indent[:-4]
            lines += [indent + "end if;"]
        if reset_action is not None:
            lines += ["        end if;"]
        return lines + ["    end if;", "end process;"]

    notes, declarations, body = [], [], []

    if kind == "Counter":
        modulo = integer("modulo", 2)
        bits = (modulo - 1).bit_length()
        ports = clocked_ports([f"q : out unsigned({bits-1} downto 0)"], p["reset"], p["enable"])
        declarations = [f"signal count : natural range 0 to {modulo-1} := 0;"]
        body = process([f"if count = {modulo-1} then", "    count <= 0;", "else", "    count <= count + 1;", "end if;"],
                       ["count <= 0;"] if p["reset"] else None, p["enable"])
        body += [f"q <= to_unsigned(count, {bits});"]

    elif kind == "Clock Enable":
        clock, frequency = integer("clock"), integer("frequency")
        n = divider(clock, frequency)
        notes = [f"Actual pulse rate: {clock/n:.9g} Hz (one clock cycle per pulse)."]
        ports = clocked_ports(["tick : out std_logic"])
        declarations = [f"signal count : natural range 0 to {n-1} := 0;"]
        body = process(["tick <= '0';", f"if count = {n-1} then", "    count <= 0;", "    tick <= '1';", "else", "    count <= count + 1;", "end if;"], ["count <= 0;", "tick <= '0';"])

    elif kind == "Clock Divider":
        clock, frequency = integer("clock"), integer("frequency")
        n = divider(clock, 2 * frequency)
        actual = clock / (2 * n)
        error = abs(actual - frequency) / frequency * 100
        notes = [f"Actual output frequency: {actual:.9g} Hz.",
                 f"Relative error: {error:.6g}%.",
                 "Duty cycle: 50%. Use appropriate clock routing and timing constraints if used as a clock."]
        ports = clocked_ports(["clk_out : out std_logic"], reset=p["reset"])
        declarations = [f"signal count : natural range 0 to {n-1} := 0;",
                        "signal clk_div : std_logic := '0';"]
        body = process([f"if count = {n-1} then", "    count <= 0;",
                        "    clk_div <= not clk_div;", "else",
                        "    count <= count + 1;", "end if;"],
                       ["count <= 0;", "clk_div <= '0';"] if p["reset"] else None)
        body += ["clk_out <= clk_div;"]

    elif kind == "PWM":
        clock, frequency = integer("clock"), integer("frequency")
        bits = integer("bits", 1, 24)
        steps = 2**bits
        n = divider(clock, frequency * steps)
        notes = [f"Actual PWM frequency: {clock/(n*steps):.9g} Hz.", f"Duty input: 0 = 0%, {steps} or higher = 100%."]
        ports = clocked_ports([f"duty : in unsigned({bits} downto 0)", "pwm_out : out std_logic"])
        declarations = [f"signal prescaler : natural range 0 to {n-1} := 0;", f"signal phase : unsigned({bits-1} downto 0) := (others => '0');"]
        body = process([f"if prescaler = {n-1} then", "    prescaler <= 0;", "    phase <= phase + 1;", "else", "    prescaler <= prescaler + 1;", "end if;"], ["prescaler <= 0;", "phase <= (others => '0');"])
        body += [f"pwm_out <= '1' when rst = '0' and resize(phase, {bits+1}) < duty else '0';"]
        notes += ["Keep duty stable for a PWM period to avoid mid-period changes."]

    elif kind == "Multiplexer":
        inputs, bits = integer("inputs", 2, 256), integer("bits", 1, 1024)
        select_bits = (inputs - 1).bit_length()
        ports = [f"data_in : in std_logic_vector({inputs*bits-1} downto 0)", f"sel : in unsigned({select_bits-1} downto 0)", f"q : out std_logic_vector({bits-1} downto 0)"]
        notes = [f"Input 0 occupies bits {bits-1} downto 0. Out-of-range selections return zero."]
        body = ["process (data_in, sel)", "    variable index : natural;", "begin", "    index := to_integer(sel);", f"    if index < {inputs} then", f"        q <= data_in((index+1)*{bits}-1 downto index*{bits});", "    else", "        q <= (others => '0');", "    end if;", "end process;"]

    elif kind == "Register":
        bits = integer("bits", 1, 1024)
        ports = clocked_ports([f"d : in std_logic_vector({bits-1} downto 0)", f"q : out std_logic_vector({bits-1} downto 0)"], p["reset"], p["enable"])
        body = process(["q <= d;"], ["q <= (others => '0');"] if p["reset"] else None, p["enable"])

    elif kind == "Edge Detector":
        edge = choice("edge", ("Rising", "Falling", "Both"))
        expr = {"Rising": "din and not previous", "Falling": "not din and previous", "Both": "din xor previous"}[edge]
        ports = clocked_ports(["din : in std_logic", "pulse : out std_logic"])
        declarations = ["signal previous : std_logic := '0';"]
        body = process([f"pulse <= {expr};", "previous <= din;"], ["previous <= '0';", "pulse <= '0';"])
        notes = ["din must be synchronous to clk; use a synchronizer for asynchronous inputs."]

    elif kind == "Shift Register":
        bits = integer("bits", 2, 1024)
        direction = choice("direction", ("Left", "Right"))
        ports = clocked_ports(["din : in std_logic", f"q : out std_logic_vector({bits-1} downto 0)"], enable=True)
        declarations = [f"signal data_reg : std_logic_vector({bits-1} downto 0) := (others => '0');"]
        expr = f"data_reg({bits-2} downto 0) & din" if direction == "Left" else f"din & data_reg({bits-1} downto 1)"
        body = process([f"data_reg <= {expr};"], ["data_reg <= (others => '0');"], True) + ["q <= data_reg;"]

    elif kind == "Synchronizer":
        stages = integer("stages", 2, 32)
        ports = clocked_ports(["din : in std_logic", "dout : out std_logic"], reset=False)
        declarations = [f"signal sync_ff : std_logic_vector({stages-1} downto 0) := (others => '0');", "attribute ASYNC_REG : string;", 'attribute ASYNC_REG of sync_ff : signal is "TRUE";']
        body = process([f"sync_ff <= sync_ff({stages-2} downto 0) & din;"]) + [f"dout <= sync_ff({stages-1});"]
        notes = ["Single-bit asynchronous input only. ASYNC_REG helps Vivado place the flip-flops."]

    elif kind == "LFSR":
        bits = integer("bits", 2, 64)
        try:
            taps = [int(x.strip()) for x in str(p["taps"]).split(",")]
        except ValueError:
            raise ValueError("Enter comma-separated tap indices, e.g. 7,5,4,3.")
        if len(set(taps)) != len(taps) or any(t < 0 or t >= bits for t in taps) or bits-1 not in taps:
            raise ValueError(f"Taps must be distinct, within 0..{bits-1}, and include {bits-1}.")
        ports = clocked_ports([f"q : out std_logic_vector({bits-1} downto 0)"], enable=True)
        declarations = [f"signal lfsr_reg : std_logic_vector({bits-1} downto 0) := (0 => '1', others => '0');", "signal feedback : std_logic;"]
        body = ["feedback <= " + " xor ".join(f"lfsr_reg({t})" for t in taps) + ";"]
        body += process([f"lfsr_reg <= lfsr_reg({bits-2} downto 0) & feedback;"], ["lfsr_reg <= (0 => '1', others => '0');"], True) + ["q <= lfsr_reg;"]
        notes = ["Left-shifting XOR LFSR, nonzero seed. Period depends on the selected taps."]

    elif kind == "UART TX":
        clock, baud = integer("clock"), integer("baud")
        n = divider(clock, baud)
        notes = [f"Actual baud rate: {clock/n:.9g} baud (8N1, LSB first).", "Pulse start for one cycle when busy = '0'."]
        ports = clocked_ports(["start : in std_logic", "data_in : in std_logic_vector(7 downto 0)", "tx : out std_logic", "busy : out std_logic"])
        declarations = ["signal frame_reg : std_logic_vector(9 downto 0) := (others => '1');", f"signal count : natural range 0 to {n-1} := 0;", "signal bit_index : natural range 0 to 9 := 0;", "signal active : std_logic := '0';"]
        body = process(["if active = '0' then", "    if start = '1' then", "        frame_reg <= '1' & data_in & '0';", "        count <= 0;", "        bit_index <= 0;", "        active <= '1';", "    end if;", f"elsif count = {n-1} then", "    count <= 0;", "    if bit_index = 9 then", "        active <= '0';", "    else", "        bit_index <= bit_index + 1;", "    end if;", "else", "    count <= count + 1;", "end if;"], ["frame_reg <= (others => '1');", "count <= 0;", "bit_index <= 0;", "active <= '0';"])
        body += ["tx <= frame_reg(bit_index) when active = '1' else '1';", "busy <= active;"]

    elif kind == "Half Adder":
        ports = ["a : in std_logic", "b : in std_logic", "s : out std_logic", "carry : out std_logic"]
        body = ["s <= a xor b;", "carry <= a and b;"]

    elif kind == "Adder":
        bits = integer("bits", 1, 1024)
        ports = [f"a : in unsigned({bits-1} downto 0)", f"b : in unsigned({bits-1} downto 0)"]
        if p["carry"]:
            ports += ["cin : in std_logic"]
        ports += [f"s : out unsigned({bits-1} downto 0)", "cout : out std_logic"]
        declarations = [f"signal total : unsigned({bits} downto 0);"]
        expr = f"resize(a, {bits+1}) + resize(b, {bits+1})"
        body = [f"total <= {expr} + 1 when cin = '1' else {expr};" if p["carry"] else f"total <= {expr};",
                f"s <= total({bits-1} downto 0);", f"cout <= total({bits});"]

    elif kind == "Multiplier":
        a, b = integer("a_bits", 1, 1024), integer("b_bits", 1, 1024)
        t = "signed" if p["signed"] else "unsigned"
        ports = [f"a : in {t}({a-1} downto 0)", f"b : in {t}({b-1} downto 0)", f"product : out {t}({a+b-1} downto 0)"]
        body = ["product <= a * b;"]

    elif kind == "Demultiplexer":
        n, b = integer("outputs", 2, 256), integer("bits", 1, 1024)
        w = (n-1).bit_length()
        ports = [f"data_in : in std_logic_vector({b-1} downto 0)", f"sel : in unsigned({w-1} downto 0)", f"data_out : out std_logic_vector({n*b-1} downto 0)"]
        body = ["process (data_in, sel)", f"    variable result : std_logic_vector({n*b-1} downto 0);", "begin", "    result := (others => '0');", f"    for i in 0 to {n-1} loop", f"        if sel = to_unsigned(i, {w}) then", f"            result((i+1)*{b}-1 downto i*{b}) := data_in;", "        end if;", "    end loop;", "    data_out <= result;", "end process;"]
        notes = ["Output i occupies bits (i+1)*width-1 downto i*width; invalid select gives zero."]

    elif kind == "Decoder":
        b = integer("bits", 1, 10)
        ports = [f"data_in : in unsigned({b-1} downto 0)", f"data_out : out std_logic_vector({2**b-1} downto 0)"]
        body = [f"data_out <= std_logic_vector(shift_left(to_unsigned(1, {2**b}), to_integer(data_in)));"]

    elif kind in ("Encoder", "Priority Encoder"):
        n = integer("inputs", 2, 1024)
        w = (n-1).bit_length()
        ports = [f"data_in : in std_logic_vector({n-1} downto 0)", f"code : out unsigned({w-1} downto 0)", "valid : out std_logic"]
        body = ["process (data_in)", "    variable hits : natural;", f"    variable index_v : unsigned({w-1} downto 0);", "begin", "    hits := 0;", "    index_v := (others => '0');", f"    for i in 0 to {n-1} loop", "        if data_in(i) = '1' then", "            hits := hits + 1;", f"            index_v := to_unsigned(i, {w});", "        end if;", "    end loop;", "    code <= (others => '0');", "    valid <= '0';", "    if hits > 0 then" if kind == "Priority Encoder" else "    if hits = 1 then", "        code <= index_v;", "        valid <= '1';", "    end if;", "end process;"]
        notes = ["Highest index wins." if kind == "Priority Encoder" else "Valid only for a one-hot input."]

    elif kind == "FIFO":
        b, d = integer("bits", 1, 1024), integer("depth", 2, 65536)
        ports = clocked_ports(["wr_en : in std_logic", "rd_en : in std_logic", f"data_in : in std_logic_vector({b-1} downto 0)", f"data_out : out std_logic_vector({b-1} downto 0)", "full : out std_logic", "empty : out std_logic", "rd_valid : out std_logic"])
        declarations = [f"type mem_t is array (0 to {d-1}) of std_logic_vector({b-1} downto 0);", "signal mem : mem_t;", f"signal wp, rp : natural range 0 to {d-1} := 0;", f"signal used : natural range 0 to {d} := 0;"]
        body = process(["rd_valid <= '0';", f"if wr_en = '1' and used < {d} then", "    mem(wp) <= data_in;", f"    if wp = {d-1} then wp <= 0; else wp <= wp + 1; end if;", "end if;", "if rd_en = '1' and used > 0 then", "    data_out <= mem(rp);", "    rd_valid <= '1';", f"    if rp = {d-1} then rp <= 0; else rp <= rp + 1; end if;", "end if;", f"if wr_en = '1' and used < {d} and not (rd_en = '1' and used > 0) then", "    used <= used + 1;", f"elsif rd_en = '1' and used > 0 and not (wr_en = '1' and used < {d}) then", "    used <= used - 1;", "end if;"], ["wp <= 0;", "rp <= 0;", "used <= 0;", "rd_valid <= '0';", "data_out <= (others => '0');"])
        body += [f"full <= '1' when used = {d} else '0';", "empty <= '1' when used = 0 else '0';"]
        notes = ["Single clock FIFO; writes when full and reads when empty are ignored, including simultaneous requests at boundaries."]

    elif kind in ("RAM", "ROM"):
        b = integer("bits", 1, 256)
        if kind == "ROM":
            try:
                values = [int(x.strip()) for x in p["values"].split(",")]
            except ValueError:
                raise ValueError("ROM contents must be comma-separated decimal integers.")
            if not 1 <= len(values) <= 65536 or any(not 0 <= v < 2**b for v in values):
                raise ValueError("ROM contents exceed depth or data width.")
            d = len(values)
        else:
            d = integer("depth", 2, 65536)
        w = max(1, (d-1).bit_length())
        ports = ["clk : in std_logic", f"addr : in unsigned({w-1} downto 0)"]
        if kind == "RAM":
            ports += ["we : in std_logic", f"data_in : in std_logic_vector({b-1} downto 0)"]
        ports += [f"data_out : out std_logic_vector({b-1} downto 0)"]
        declarations = [f"type mem_t is array (0 to {d-1}) of std_logic_vector({b-1} downto 0);"]
        if kind == "ROM":
            declarations += ["constant mem : mem_t := (", *[f'    {i} => "{v:0{b}b}"'+ ("," if i < d-1 else "") for i,v in enumerate(values)], ");"]
        else:
            declarations += ["signal mem : mem_t;"]
        action = [f"if to_integer(addr) < {d} then"]
        if kind == "RAM":
            action += ["    if we = '1' then", "        mem(to_integer(addr)) <= data_in;", "    end if;"]
        action += ["    data_out <= mem(to_integer(addr));", "else", "    data_out <= (others => '0');", "end if;"]
        body = process(action)
        notes = ["Synchronous read; RAM is read-first and uninitialized." if kind == "RAM" else "Synchronous read; out-of-range addresses return zero."]

    elif kind == "Debouncer":
        clk, ms = integer("clock"), integer("ms")
        n = max(1, (clk*ms+999)//1000)
        if n > 2**31-1:
            raise ValueError("Debounce interval too long.")
        ports = clocked_ports(["button : in std_logic", "clean : out std_logic"])
        declarations = ["signal sync1, sync2, stable : std_logic := '0';", f"signal count : natural range 0 to {n-1} := 0;"]
        body = process(["sync1 <= button;", "sync2 <= sync1;", "if sync2 = stable then", "    count <= 0;", f"elsif count = {n-1} then", "    stable <= sync2;", "    count <= 0;", "else", "    count <= count + 1;", "end if;"], ["sync1 <= '0';", "sync2 <= '0';", "stable <= '0';", "count <= 0;"]) + ["clean <= stable;"]

    elif kind == "BCD to 7 Segment":
        polarity = choice("polarity", ("Common cathode", "Common anode"))
        patterns = ["0111111", "0000110", "1011011", "1001111", "1100110", "1101101", "1111101", "0000111", "1111111", "1101111"]
        if polarity == "Common anode":
            patterns = [x.translate(str.maketrans("01", "10")) for x in patterns]
        blank = "1111111" if polarity == "Common anode" else "0000000"
        ports = ["bcd : in std_logic_vector(3 downto 0)", "seg : out std_logic_vector(6 downto 0)"]
        body = ["with bcd select", "    seg <="] + [f'        "{v}" when "{i:04b}",' for i,v in enumerate(patterns)] + [f'        "{blank}" when others;']
        notes = ["Segment order: gfedcba; invalid BCD values blank the display."]

    elif kind == "Binary to BCD":
        b = integer("bits", 1, 128)
        d = len(str(2**b-1))
        ports = [f"binary_in : in unsigned({b-1} downto 0)", f"bcd : out std_logic_vector({4*d-1} downto 0)"]
        body = ["process (binary_in)", f"    variable digits : unsigned({4*d-1} downto 0);", "begin", "    digits := (others => '0');", f"    for i in {b-1} downto 0 loop", f"        for j in 0 to {d-1} loop", "            if digits(4*j+3 downto 4*j) > 4 then", "                digits(4*j+3 downto 4*j) := digits(4*j+3 downto 4*j) + 3;", "            end if;", "        end loop;", "        digits := shift_left(digits, 1);", "        digits(0) := binary_in(i);", "    end loop;", "    bcd <= std_logic_vector(digits);", "end process;"]
        notes = ["Combinational double dabble; least significant decimal digit in bits 3 downto 0."]

    elif kind == "Quadrature Decoder":
        b = integer("bits", 2, 1024)
        ports = clocked_ports(["a : in std_logic", "b : in std_logic", f"position : out signed({b-1} downto 0)"])
        declarations = ["signal sync1, sync2, prev_ab : std_logic_vector(1 downto 0) := (others => '0');", "signal ready_count : natural range 0 to 3 := 0;", f"signal pos : signed({b-1} downto 0) := (others => '0');"]
        body = process(["sync1 <= a & b;", "sync2 <= sync1;", "prev_ab <= sync2;", "if ready_count < 3 then", "    ready_count <= ready_count + 1;", "else", "    case std_logic_vector'(prev_ab & sync2) is", '        when "0001" | "0111" | "1110" | "1000" => pos <= pos + 1;', '        when "0010" | "1011" | "1101" | "0100" => pos <= pos - 1;', "        when others => null;", "    end case;", "end if;"], ["sync1 <= (others => '0');", "sync2 <= (others => '0');", "prev_ab <= (others => '0');", "ready_count <= 0;", "pos <= (others => '0');"]) + ["position <= pos;"]
        notes = ["X4 decoding; illegal transitions ignored; signed counter wraps on overflow."]

    elif kind == "ALU":
        b = integer("bits", 1, 1024)
        ports = [f"a : in unsigned({b-1} downto 0)", f"b : in unsigned({b-1} downto 0)", "op : in std_logic_vector(2 downto 0)", f"result : out unsigned({b-1} downto 0)", "zero : out std_logic", "carry : out std_logic"]
        declarations = [f"signal value : unsigned({b} downto 0);"]
        body = ["with op select", "    value <=", f'        resize(a, {b+1}) + resize(b, {b+1}) when "000",', f'        resize(a, {b+1}) - resize(b, {b+1}) when "001",', '        \'0\' & (a and b) when "010",', '        \'0\' & (a or b) when "011",', '        \'0\' & (a xor b) when "100",', '        \'0\' & (not a) when "101",', f'        shift_left(resize(a, {b+1}), 1) when "110",', "        '0' & shift_right(a, 1) when others;", f"result <= value({b-1} downto 0);", f"zero <= '1' when value({b-1} downto 0) = 0 else '0';", f"carry <= value({b});"]
        notes = ["op: ADD SUB AND OR XOR NOT SHL SHR; carry denotes borrow for subtraction."]

    elif kind == "Watchdog Timer":
        n = integer("cycles")
        ports = clocked_ports(["kick : in std_logic", "timeout : out std_logic"])
        declarations = [f"signal count : natural range 0 to {n} := 0;"]
        body = process(["if kick = '1' then", "    count <= 0;", f"elsif count < {n} then", "    count <= count + 1;", "end if;"], ["count <= 0;"]) + [f"timeout <= '1' when count = {n} else '0';"]
        notes = ["Timeout remains asserted until kick or reset."]

    elif kind == "UART RX":
        clk, baud = integer("clock"), integer("baud")
        n = divider(clk, baud)
        if n < 4:
            raise ValueError("UART RX needs at least four clock cycles per bit.")
        ports = clocked_ports(["rx : in std_logic", "data_out : out std_logic_vector(7 downto 0)", "valid : out std_logic", "frame_error : out std_logic"])
        declarations = ["type state_t is (idle, start_bit, data_bits, stop_bit);", "signal state : state_t := idle;", "signal rx_meta, rx_sync : std_logic := '1';", f"signal count : natural range 0 to {n-1} := 0;", "signal idx : natural range 0 to 7 := 0;", "signal data_reg : std_logic_vector(7 downto 0) := (others => '0');"]
        body = process(["rx_meta <= rx;", "rx_sync <= rx_meta;", "valid <= '0';", "frame_error <= '0';", "case state is", "    when idle =>", "        if rx_sync = '0' then", f"            count <= {n//2-1};", "            state <= start_bit;", "        end if;", "    when start_bit =>", "        if count = 0 then", "            if rx_sync = '0' then", f"                count <= {n-1};", "                idx <= 0;", "                state <= data_bits;", "            else", "                state <= idle;", "            end if;", "        else count <= count - 1; end if;", "    when data_bits =>", "        if count = 0 then", "            data_reg(idx) <= rx_sync;", f"            count <= {n-1};", "            if idx = 7 then state <= stop_bit; else idx <= idx + 1; end if;", "        else count <= count - 1; end if;", "    when stop_bit =>", "        if count = 0 then", "            if rx_sync = '1' then", "                data_out <= data_reg;", "                valid <= '1';", "            else frame_error <= '1'; end if;", "            state <= idle;", "        else count <= count - 1; end if;", "end case;"], ["rx_meta <= '1';", "rx_sync <= '1';", "state <= idle;", "count <= 0;", "idx <= 0;", "data_reg <= (others => '0');", "data_out <= (others => '0');", "valid <= '0';", "frame_error <= '0';"])
        notes = [f"8N1, LSB first, midpoint sampling, actual baud rate {clk/n:.9g}.", "valid and frame_error are one-cycle pulses; no receive buffering."]

    elif kind == "SPI Master":
        clk, f, b = integer("clock"), integer("frequency"), integer("bits", 1, 256)
        n = divider(clk, 2*f)
        ports = clocked_ports(["start : in std_logic", f"data_in : in std_logic_vector({b-1} downto 0)", f"data_out : out std_logic_vector({b-1} downto 0)", "miso : in std_logic", "mosi : out std_logic", "sclk : out std_logic", "cs_n : out std_logic", "busy : out std_logic", "done : out std_logic"])
        declarations = ["signal active, phase : std_logic := '0';", f"signal count : natural range 0 to {n-1} := 0;", f"signal idx : natural range 0 to {b-1} := {b-1};", f"signal tx_reg, rx_reg : std_logic_vector({b-1} downto 0) := (others => '0');"]
        body = process(["done <= '0';", "if active = '0' then", "    if start = '1' then", "        active <= '1';", "        phase <= '0';", "        count <= 0;", f"        idx <= {b-1};", "        tx_reg <= data_in;", "    end if;", f"elsif count = {n-1} then", "    count <= 0;", "    if phase = '0' then", "        phase <= '1';", "        rx_reg(idx) <= miso;", "    else", "        phase <= '0';", "        if idx = 0 then", "            active <= '0';", "            data_out <= rx_reg;", "            done <= '1';", "        else idx <= idx - 1; end if;", "    end if;", "else count <= count + 1; end if;"], ["active <= '0';", "phase <= '0';", "count <= 0;", f"idx <= {b-1};", "tx_reg <= (others => '0');", "rx_reg <= (others => '0');", "data_out <= (others => '0');", "done <= '0';"])
        body += ["sclk <= phase;", "cs_n <= not active;", "busy <= active;", "mosi <= tx_reg(idx) when active = '1' else '0';"]
        notes = [f"Mode 0 (CPOL=0, CPHA=0), MSB first, actual SCLK {clk/(2*n):.9g} Hz.", "Pulse start when idle; single frame per CS assertion; sample timing must be checked against slave requirements."]

    elif kind == "I2C Master":
        clk, f = integer("clock"), integer("frequency", 1, 100000)
        n = divider(clk, 4*f)
        if n < 3:
            raise ValueError("I2C requires at least three input cycles per quarter period.")
        ports = clocked_ports(["start : in std_logic", "address : in std_logic_vector(6 downto 0)", "data_in : in std_logic_vector(7 downto 0)", "scl : inout std_logic", "sda : inout std_logic", "busy : out std_logic", "done : out std_logic", "nack : out std_logic"])
        declarations = ["type state_t is (idle, start_hold, bit_setup, bit_low, bit_rise, bit_high, bit_fall, ack_setup, ack_low, ack_rise, ack_high, ack_fall, stop_setup, stop_low, stop_rise, stop_release, stop_hold);", "signal state : state_t := idle;", "signal scl_low, sda_low : std_logic := '0';", "signal scl_meta, scl_sync, sda_meta, sda_sync : std_logic := '1';", "signal frame_reg : std_logic_vector(15 downto 0) := (others => '0');", "signal idx : natural range 0 to 15 := 15;", f"signal count : natural range 0 to {n-1} := 0;", "signal failed : std_logic := '0';"]
        body = process(["scl_meta <= to_X01(scl);", "scl_sync <= scl_meta;", "sda_meta <= to_X01(sda);", "sda_sync <= sda_meta;", "done <= '0';", "if state = idle then", "    count <= 0;", "    if start = '1' and scl_sync = '1' and sda_sync = '1' then", "        frame_reg <= address & '0' & data_in;", "        idx <= 15;", "        failed <= '0';", "        sda_low <= '1';", "        state <= start_hold;", "    end if;", "elsif (state = bit_rise or state = bit_high or state = ack_rise or state = ack_high or state = stop_rise) and scl_sync /= '1' then", "    count <= 0; -- wait for released SCL (clock stretching)", f"elsif count = {n-1} then", "    count <= 0;", "    case state is", "        when start_hold => scl_low <= '1'; state <= bit_setup;", "        when bit_setup => sda_low <= not frame_reg(idx); state <= bit_low;", "        when bit_low => scl_low <= '0'; state <= bit_rise;", "        when bit_rise => state <= bit_high;", "        when bit_high => scl_low <= '1'; state <= bit_fall;", "        when bit_fall =>", "            if idx = 8 or idx = 0 then state <= ack_setup;", "            else idx <= idx - 1; sda_low <= not frame_reg(idx-1); state <= bit_low; end if;", "        when ack_setup => sda_low <= '0'; state <= ack_low;", "        when ack_low => scl_low <= '0'; state <= ack_rise;", "        when ack_rise => state <= ack_high;", "        when ack_high =>", "            if sda_sync /= '0' then failed <= '1'; end if;", "            scl_low <= '1'; state <= ack_fall;", "        when ack_fall =>", "            if failed = '1' or idx = 0 then state <= stop_setup;", "            else idx <= 7; sda_low <= not frame_reg(7); state <= bit_low; end if;", "        when stop_setup => sda_low <= '1'; state <= stop_low;", "        when stop_low => scl_low <= '0'; state <= stop_rise;", "        when stop_rise => state <= stop_release;", "        when stop_release => sda_low <= '0'; state <= stop_hold;", "        when stop_hold => done <= '1'; state <= idle;", "        when others => state <= idle;", "    end case;", "else count <= count + 1; end if;"], ["state <= idle;", "scl_low <= '0';", "sda_low <= '0';", "scl_meta <= '1';", "scl_sync <= '1';", "sda_meta <= '1';", "sda_sync <= '1';", "frame_reg <= (others => '0');", "idx <= 15;", "count <= 0;", "failed <= '0';", "done <= '0';"])
        body += ["scl <= '0' when scl_low = '1' else 'Z';", "sda <= '0' when sda_low = '1' else 'Z';", "busy <= '0' when state = idle else '1';", "nack <= failed;"]
        notes = [f"Single-master, 7-bit address, one-byte WRITE only; nominal SCL <= {clk/(4*n):.9g} Hz (synchronization/stretching may slow it).", "External pull-ups required; connect open-drain pins at top level. No arbitration, reads, repeated START, or stretch timeout.", "Check bus timing and electrical constraints on the target board; pulse start only when bus is free."]

    elif kind == "FIR Filter":
        b = integer("bits", 2, 128)
        try:
            coeff = [int(x.strip()) for x in p["coefficients"].split(",")]
        except ValueError:
            raise ValueError("Enter comma-separated integer coefficients.")
        if not 1 <= len(coeff) <= 128 or any(abs(c) > 2**30-1 for c in coeff):
            raise ValueError("Use 1..128 coefficients in the range -(2^30-1)..2^30-1.")
        n = len(coeff)
        cwidth = max(2, max(abs(c).bit_length()+1 for c in coeff))
        w = b + cwidth + (n-1).bit_length()
        ports = clocked_ports([f"sample_in : in signed({b-1} downto 0)", f"sample_out : out signed({w-1} downto 0)"], enable=True)
        declarations = [f"type samples_t is array (0 to {n-1}) of signed({b-1} downto 0);", "signal history : samples_t := (others => (others => '0'));", f"type coeff_t is array (0 to {n-1}) of signed({cwidth-1} downto 0);", "constant coeff : coeff_t := (" + ", ".join(f"{i} => to_signed({c}, {cwidth})" for i,c in enumerate(coeff)) + ");"]
        body = ["process (clk)", f"    variable acc : signed({w-1} downto 0);", "begin", "    if rising_edge(clk) then", "        if rst = '1' then", "            history <= (others => (others => '0'));", "            sample_out <= (others => '0');", "        elsif en = '1' then", f"            acc := resize(sample_in * coeff(0), {w});", f"            for i in 1 to {n-1} loop", f"                acc := acc + resize(history(i-1) * coeff(i), {w});", "                history(i) <= history(i-1);", "            end loop;", "            history(0) <= sample_in;", "            sample_out <= acc;", "        end if;", "    end if;", "end process;"]
        notes = ["Signed integer coefficients, direct-form FIR, registered full-width output; en marks a new sample.", "No coefficient scaling or output truncation; choose external scaling for fixed-point use."]

    elif kind == "PI Controller":
        b, g = integer("bits", 2, 64), integer("gain_bits", 2, 30)
        frac = integer("fraction", 0, g-1)
        try:
            kp, ki = int(p["kp"]), int(p["ki"])
        except (ValueError, TypeError):
            raise ValueError("Kp and Ki must be scaled integers.")
        if any(not -(2**(g-1)) <= k < 2**(g-1) for k in (kp, ki)):
            raise ValueError("Gain exceeds signed gain width.")
        w = b+g+2
        # Integral clamped to output range in scaled units, products and sum widened.
        ports = clocked_ports([f"error_in : in signed({b-1} downto 0)", f"control_out : out signed({b-1} downto 0)"], enable=True)
        declarations = [f"constant KP : signed({g-1} downto 0) := to_signed({kp}, {g});", f"constant KI : signed({g-1} downto 0) := to_signed({ki}, {g});", f"constant OUT_MAX : signed({b-1} downto 0) := ( {b-1} => '0', others => '1');", f"constant OUT_MIN : signed({b-1} downto 0) := ( {b-1} => '1', others => '0');", f"constant I_MAX : signed({w-1} downto 0) := shift_left(resize(OUT_MAX, {w}), {frac});", f"constant I_MIN : signed({w-1} downto 0) := shift_left(resize(OUT_MIN, {w}), {frac});", f"signal integral : signed({w-1} downto 0) := (others => '0');"]
        body = ["process (clk)", f"    variable i_next, sum_v : signed({w-1} downto 0);", "begin", "    if rising_edge(clk) then", "        if rst = '1' then", "            integral <= (others => '0');", "            control_out <= (others => '0');", "        elsif en = '1' then", f"            i_next := integral + resize(error_in * KI, {w});", "            if i_next > I_MAX then i_next := I_MAX;", "            elsif i_next < I_MIN then i_next := I_MIN; end if;", "            integral <= i_next;", f"            sum_v := shift_right(i_next + resize(error_in * KP, {w}), {frac});", f"            if sum_v > resize(OUT_MAX, {w}) then control_out <= OUT_MAX;", f"            elsif sum_v < resize(OUT_MIN, {w}) then control_out <= OUT_MIN;", f"            else control_out <= resize(sum_v, {b}); end if;", "        end if;", "    end if;", "end process;"]
        notes = [f"Discrete PI: Kp={kp}/2^{frac}, Ki={ki}/2^{frac} per sample (include sample period in Ki).", "Signed fixed-point gains, integral clamping and output saturation; arithmetic right shift rounds toward minus infinity.", "Tune and validate gains for the target plant; not a complete closed-loop controller."]

    # Entity names must not clash with their own interface declarations.
    if name.lower() in {port.split(":")[0].strip().lower() for port in ports}:
        raise ValueError("Entity name must differ from its port names.")
    lines = ["library IEEE;", "use IEEE.STD_LOGIC_1164.ALL;", "use IEEE.NUMERIC_STD.ALL;", ""]
    lines += ["-- " + note for note in notes]
    lines += [f"entity {name} is", "    port (", ";\n".join("        " + port for port in ports), "    );", f"end {name};", "", f"architecture RTL of {name} is"]
    lines += ["    " + line for line in declarations]
    lines += ["begin"] + ["    " + line for line in body] + ["end RTL;"]
    return "\n".join(lines)


