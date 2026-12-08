<!--
MIT License

Copyright (c) 2021 Othneil Drew

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

-->

<!-- PROJECT LOGO -->
<br />
<div align="center">
  <a href="https://github.com/rplab/LS_Pycro_App">
    <img src="https://raw.githubusercontent.com/rplab/LS_Pycro_App/master/app_icon.png" alt="Logo" width="80" height="80">
  </a>

## LS_Pycro_App

  <p align="left">
    LS_Pycro_App is a Pycro-Manager-based hardware control and image acquisition application for light sheet microscopes in the Parthasarathy Lab in the Department of Physics at the University of Oregon.
  </p>
</div>



<!-- TABLE OF CONTENTS -->
<details>
  <summary>Table of Contents</summary>
  <ol>
    <li>
      <a href="#getting-started">Getting Started</a>
      <ul>
        <li><a href="#prerequisites">Prerequisites</a></li>
        <li><a href="#installation">Installation</a></li>
        <li><a href="#starting">Starting</a></li>
      </ul>
    </li>
    <li><a href="#license">License</a></li>
    <li><a href="#contact">Contact</a></li>
    <li><a href="#acknowledgments">Acknowledgments</a></li>
  </ol>
</details>



<!-- GETTING STARTED -->
## Getting Started

Minimal instructions below. See [instructions_setup_microscope_software_from_scratch.md](LS_Pycro_App/setup_from_scratch/instructions_setup_microscope_software_from_scratch.md) for more detailed instructions.

### Prerequisites

This program requires:
- Python 3.9 or later
- Micromanager installation

### Installation

1. Clone the repo
   ```sh
   git clone https://github.com/rplab/LS_Pycro_App
   ```
2. Install dependencies from requirements.txt file
   ```sh
   pip install -r /path/to/requirements.txt
   ```

### Starting

1. Open Micro-Manager, select tools-options, and ensure the box that says Run server on port 4827 is checked.

2. Run `app_start.py`

### Lightsheet readout mode

For confocal line detection on Klamath (Hamamatsu lightsheet readout synchronized with the galvo sweep), see [LSRM_GUIDE.md](LSRM_GUIDE.md): how the timing works, setting up, and diagnosing images.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- LICENSE -->
## License

Distributed under the MIT License. See `LICENSE.txt` for more information.

<p align="right">(<a href="#readme-top">back to top</a>)</p>



<!-- CONTACT -->
## Contact

Email: rpbiolab@gmail.com

Project Link: [https://github.com/rplab/LS_Pycro_App](https://github.com/rplab/LS_Pycro_App)

<p align="right">(<a href="#readme-top">back to top</a>)</p>



<!-- ACKNOWLEDGMENTS -->
## Acknowledgments

* [Pycro-Manager](https://github.com/micro-manager/pycro-manager)
* [Micro-Manager](https://github.com/micro-manager/micro-manager)
* [PyQt5](https://github.com/PyQt5/PyQt)

<p align="right">(<a href="#readme-top">back to top</a>)</p>
