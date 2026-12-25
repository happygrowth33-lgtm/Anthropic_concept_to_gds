# S = work folder: S/ucie_repo is the repository, S/eda/bin Verilator and Python, S/build the builds
export S=${S:?set S to the work folder}
export PATH=$S/eda/bin:$PATH BUILD_ROOT=$S/build/ucie_a JOBS=1
