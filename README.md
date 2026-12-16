
<div align="center">

  <img src="Github_assets/GitHub_README_banner.png" alt="VHDL Assistant" width="100%">

  <br>

  **An open-source VHDL development toolkit designed for students learning digital design and FPGA programming.**

  ![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
  ![VHDL](https://img.shields.io/badge/VHDL-7053D9?style=flat-square)
  ![Windows](https://img.shields.io/badge/Windows-0078D4?style=flat-square)
  ![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)

  ![Stars](https://img.shields.io/github/stars/omarhad1/VHDL-Assistant?style=flat-square)
  ![Forks](https://img.shields.io/github/forks/omarhad1/VHDL-Assistant?style=flat-square)
  ![Last commit](https://img.shields.io/github/last-commit/omarhad1/VHDL-Assistant?style=flat-square)

  <table>
    <tr>
      <td align="center">
        <h2>32</h2>
        Hardware generators
      </td>
      <td align="center">
        <h2>2</h2>
        Interface themes
      </td>
      <td align="center">
        <h2>100%</h2>
        Open source
      </td>
      <td align="center">
        <h2>Offline</h2>
        Local application
      </td>
    </tr>
  </table>

</div>

## About

VHDL Assistant is an open-source desktop application primarily
designed for students learning VHDL, digital electronics and
FPGA development.

The project aims to simplify repetitive coding tasks and help
students focus on understanding digital architectures rather
than spending time writing repetitive VHDL structures.

It provides automatic code generation, configurable hardware
components, testbench generation and integrated documentation
within a single workspace.

Although primarily developed for educational purposes, the
application can also be useful for educators, FPGA enthusiasts
and developers.

## Features

### Code Editor

- Automatic Port Map generation
- Component declaration and instantiation
- Generic mapping
- Automatic port mapping
- Signal declaration generation
- VHDL syntax highlighting
- Line numbering
- Clipboard integration

### Hardware Library

A collection of 32 configurable hardware generators covering
the fundamental concepts of digital design.

| Category | Hardware components |
|---|---|
| Timing and control | Counter, Clock Enable, Clock Divider, PWM, Watchdog Timer, Debouncer |
| Combinational logic | Multiplexer, Demultiplexer, Decoder, Encoder, Priority Encoder, Edge Detector |
| Arithmetic | Adder, Half Adder, Multiplier, ALU, Binary to BCD, BCD to 7 Segment |
| Memory and registers | Register, Shift Register, FIFO, RAM, ROM, LFSR |
| Communication | UART TX, UART RX, SPI Master, I2C Master |
| Signal processing and interfaces | Synchronizer, Quadrature Decoder, FIR Filter, PI Controller |

Each hardware generator provides:

- Configurable parameters
- Automatic VHDL code generation
- Functional description
- Integrated technical documentation

### Testbench Generator

- Automatic entity analysis
- Signal declaration
- DUT instantiation
- Configurable clock frequency
- Generic configuration
- Testbench skeleton generation

### User Interface

- Light and dark themes
- Responsive layout
- Adjustable interface zoom
- Hardware component search and filtering

## Educational Purpose

VHDL Assistant was developed to make digital design and FPGA
development more accessible to students.

The application is intended to complement traditional learning
by helping students:

- Understand VHDL entity instantiation.
- Explore common digital hardware architectures.
- Learn how configurable hardware components are implemented.
- Understand the structure of VHDL testbenches.
- Reduce repetitive coding tasks during laboratory sessions
  and academic projects.

The generated code is intended as a learning and development
aid. Users are encouraged to read, understand, simulate and
verify the generated architectures before using them in
real hardware designs.

## Installation

### Requirements

- Python 3
- pip
- Windows
- Microsoft Edge WebView2 Runtime

### Clone the repository

```bash
git clone https://github.com/omarhad1/VHDL-Assistant.git
cd VHDL-Assistant
```

### Install dependencies

```bash
python -m pip install -r requirements.txt
```

### Run the application

```bash
python main.py
```

The application runs locally and does not require an internet
connection after installation.

## Technologies

| Technology | Purpose |
|---|---|
| Python | Backend and VHDL generation |
| PyWebView | Desktop application |
| HTML | Interface structure |
| CSS | Styling and themes |
| JavaScript | Interface logic |
| SVG | Scalable hardware icons |
| Figma | User interface design |

## Project Structure

```text
VHDL-Assistant/
├── assets/
│   └── svg/
├── frontend/
│   ├── style.css
│   └── app.js
├── Github_assets/
│   └── GitHub_README_banner.png
├── index.html
├── main.py
├── generators.py
├── catalogue.py
├── requirements.txt
├── README.md
└── LICENSE
```

## Roadmap

- [x] Automatic Port Map generation
- [x] Component instantiation
- [x] Signal declaration generation
- [x] Testbench generation
- [x] Hardware component library
- [x] Integrated documentation
- [x] Modern HTML/CSS/JavaScript interface
- [x] Light and dark themes
- [ ] Additional hardware generators
- [ ] VHDL syntax validation
- [ ] Interactive educational examples
- [ ] Integrated simulation tools
- [ ] Standalone Windows executable
- [ ] AI integration for VHDL code generation, debugging and explanations
- [ ] Linux support

## Contributing

Contributions are welcome.

Whether you are a student, educator or developer, you can
contribute by reporting bugs, suggesting features, improving
documentation or adding new hardware generators.

Feel free to open an issue or submit a pull request.

## License

This project is released under the [MIT License](LICENSE).

## Author

Developed by **Omar Hadadi**.

A personal open-source project combining digital electronics,
FPGA development and software engineering.

---

<div align="center">

  <strong>Learn. Design. Build.</strong>

  <br>

  Made for students and the FPGA community.

  <br><br>

  If you find this project useful, consider giving it a star
  on GitHub.

</div>
