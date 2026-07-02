cmake_minimum_required(VERSION 3.20)
project(concurrency_cpp_curriculum LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(Threads REQUIRED)

function(target_compile_threads target_name)
    target_link_libraries("${target_name}" PRIVATE Threads::Threads)
endfunction()

file(GLOB_RECURSE CURRICULUM_SOURCES CONFIGURE_DEPENDS
    "${CMAKE_CURRENT_SOURCE_DIR}/content/*.cpp"
    "${CMAKE_CURRENT_SOURCE_DIR}/exercises/*.cpp"
    "${CMAKE_CURRENT_SOURCE_DIR}/capstone/*.cpp"
)

foreach(src ${CURRICULUM_SOURCES})
    file(RELATIVE_PATH rel "${CMAKE_CURRENT_SOURCE_DIR}" "${src}")
    string(REPLACE "/" "_" target "${rel}")
    string(REPLACE ".cpp" "" target "${target}")
    string(REPLACE "-" "_" target "${target}")
    add_executable("${target}" "${src}")
    target_compile_threads("${target}")
endforeach()
