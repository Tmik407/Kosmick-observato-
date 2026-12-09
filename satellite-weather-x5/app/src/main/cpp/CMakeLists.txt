cmake_minimum_required(VERSION 3.22.1)
project(x5airspy_stub LANGUAGES CXX)

add_library(x5airspy SHARED native_airspy_bridge.cpp)
target_compile_features(x5airspy PRIVATE cxx_std_17)
target_compile_options(x5airspy PRIVATE -Wall -Wextra -Werror)
